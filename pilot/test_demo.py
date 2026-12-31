"""Offline demo launcher regression tests."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import ipaddress
from pathlib import Path
import socket
import shutil
import ssl
import subprocess
import tempfile
import unittest
import uuid
from unittest.mock import patch

import demo
from pilot import phone_preview

class DemoTests(unittest.TestCase):
    def test_phone_preview_accepts_only_private_lan_interfaces(self):
        interface = phone_preview.lan_interface("192.168.1.6/24")
        self.assertEqual(str(interface.network), "192.168.1.0/24")
        for value in ("127.0.0.1/24", "0.0.0.0/0", "192.168.1.0/24", "192.168.1.255/24",
                      "192.168.1.6/31", "169.254.1.2/24", "8.8.8.8/24", "192.168.1.6", "::1/128"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                phone_preview.lan_interface(value)

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL is needed for an ephemeral test certificate")
    def test_https_preview_keeps_guest_origin_and_staff_cookie_secure(self):
        password = "fictional-password-123"
        property_id = "villa_adriatic_01"
        with tempfile.TemporaryDirectory() as directory:
            cert, key = Path(directory)/"cert.pem", Path(directory)/"key.pem"
            config = Path(directory)/"openssl.cnf"
            config.write_text("[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=local\n"
                              "[dn]\nCN=localhost\n[local]\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n",
                              encoding="ascii")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-config", str(config),
                            "-out", str(cert), "-keyout", str(key)], check=True, capture_output=True, timeout=20)
            server_tls = demo.portal.staff_tls_context(cert, key)
            client_tls = ssl.create_default_context(cafile=str(cert))
            with demo.preview(property_id, password, tls_context=server_tls) as (guest, staff):
                result, body, _ = demo.request(guest, "/", client_tls=client_tls)
                self.assertEqual(result, 200)
                self.assertIn(f"https://127.0.0.1:{staff}/".encode(), body)
                self.assertEqual(demo.request(guest, "/staff.webmanifest", client_tls=client_tls)[0], 404)
                payload = dict(property_id=property_id, event_id=str(uuid.uuid4()), rating=2, language="en",
                               feedback_text="Fictional noise", guest_email="", review_invite_consent=False,
                               contact_consent=False)
                self.assertEqual(demo.request(guest, "/api/feedback", payload, client_tls=client_tls)[0], 201)
                other = "hotel_lavanda"
                foreign = dict(payload, property_id=other, rating=5)
                self.assertEqual(demo.request(guest, "/api/feedback", foreign, client_tls=client_tls)[0], 201)
                login = {"username": "demo_staff", "password": password}
                status, _, _ = demo.request(staff, "/api/login", login, origin=f"http://127.0.0.1:{staff}",
                                            client_tls=client_tls)
                self.assertEqual(status, 403)
                status, _, headers = demo.request(staff, "/api/login", login, client_tls=client_tls)
                self.assertEqual(status, 200)
                cookie = headers["Set-Cookie"]
                self.assertTrue(cookie.startswith("__Host-gp_portal_session="))
                for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
                    self.assertIn(flag, cookie.split("; "))
                cookie = cookie.split(";", 1)[0]
                inbox = f"/api/properties/{property_id}/inbox"
                code, raw, _ = demo.request(staff, inbox, cookie=cookie, client_tls=client_tls)
                self.assertEqual(code, 200)
                self.assertEqual([row["rating"] for row in demo.json.loads(raw)["rows"]], [2])
                self.assertEqual(demo.request(staff, f"/api/properties/{other}/inbox", cookie=cookie,
                                              client_tls=client_tls)[0], 404)
                code, _, headers = demo.request(staff, "/api/logout", {}, cookie, client_tls=client_tls)
                self.assertEqual(code, 200)
                self.assertIn("Secure", headers["Set-Cookie"].split("; "))
                self.assertEqual(demo.request(staff, inbox, cookie=cookie, client_tls=client_tls)[0], 401)

            # Use a loopback interface in CI to exercise the shared LAN listener.
            loopback = ipaddress.IPv4Interface("127.0.0.1/24")
            with patch.object(phone_preview, "lan_interface", return_value=loopback):
                with phone_preview.phone_preview(loopback, 0, property_id, password, server_tls) as base:
                    port = int(base.rsplit(":", 1)[1])

                    def send(path, body=None, cookie=None):
                        return demo.request(port, path, body, cookie, client_tls=client_tls)

                    self.assertEqual(send("/staff.webmanifest")[0], 200)
                    self.assertEqual(send(f"/feedback?property={property_id}")[0], 200)
                    self.assertEqual(set(demo.json.loads(send("/api/properties")[1])["properties"]), {property_id})
                    self.assertEqual(send(inbox)[0], 401)
                    self.assertEqual(send("/api/feedback", foreign)[0], 400)
                    self.assertEqual(send("/api/feedback", payload)[0], 201)
                    status, _, headers = send("/api/login", login)
                    self.assertEqual(status, 200)
                    cookie = headers["Set-Cookie"].split(";", 1)[0]
                    self.assertEqual([row["rating"] for row in demo.json.loads(send(inbox, cookie=cookie)[1])["rows"]], [2])
                    self.assertEqual(send(f"/api/properties/{other}/inbox", cookie=cookie)[0], 404)

    def test_all_properties_offline(self):
        for prop in demo.guest.PROPERTIES:
            with self.subTest(property=prop), patch.object(demo.guest,"forward") as forward:
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    demo.check(prop)
                self.assertIn("DEMO CHECK PASSED",out.getvalue())
                forward.assert_not_called()

    def test_bounded_store_dedup_and_no_raw_feedback(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store=demo.DemoStore(directory.name, capacity=2)
        def event(prop="villa_adriatic_01",rating=1,invite=True):
            return demo.guest.payload(dict(property_id=prop,event_id=str(uuid.uuid4()),rating=rating,
                feedback_text="Fictional marker DO_NOT_RETAIN",language="en",guest_email="marker@example.invalid" if invite else "",
                review_invite_consent=invite,contact_consent=False))
        first=event()
        with ThreadPoolExecutor(max_workers=10) as pool:
            outcomes=list(pool.map(store.accept,[first]*20))
        self.assertEqual(outcomes.count("linked_demo"),1)
        self.assertEqual(outcomes.count("linked_duplicate"),19)
        other=dict(first,property_id="hotel_lavanda",rating=5)
        self.assertEqual(store.accept(other),"linked_demo")
        self.assertEqual(store.accept(event()),"full")
        self.assertEqual(store.accept(first),"linked_duplicate")
        for prop,rating,escalated in (("villa_adriatic_01",1,True),("hotel_lavanda",5,False)):
            today = demo.dt.datetime.now(demo.dt.timezone.utc).date()
            rows=store.analytics(prop, today-demo.dt.timedelta(days=1), today+demo.dt.timedelta(days=1))
            self.assertEqual(sum(r["count"] for r in rows),1)
            self.assertEqual(rows[0]["rating"],rating)
            self.assertEqual(rows[0]["escalated"],escalated)
            self.assertTrue(rows[0]["eligible"])
            self.assertFalse(rows[0]["urgent"])
        self.assertEqual(store.entries("marina_boutique"),[])
        contents=store.path.read_bytes()
        for marker in ("DO_NOT_RETAIN","marker@example.invalid",first["event_id"]):
            self.assertNotIn(marker.encode(),contents)

    def test_persistent_inbox_http_scope_conflict_and_restart(self):
        primary, other = "villa_adriatic_01", "hotel_lavanda"
        password = "fictional-password-123"
        primary_path = f"/api/properties/{primary}/inbox"
        other_path = f"/api/properties/{other}/inbox"
        fixture = dict(property_id=primary, event_id=str(uuid.uuid4()), rating=2, language="hr",
                       feedback_text="Fictional marker DO_NOT_RETAIN", guest_email="inbox@example.invalid",
                       review_invite_consent=True, contact_consent=False)

        def sign_in(port):
            status, _, headers = demo.request(port, "/api/login",
                                              {"username": "demo_staff", "password": password})
            self.assertEqual(status, 200)
            return headers["Set-Cookie"].split(";", 1)[0]

        def inbox(port, path, cookie):
            status, raw, headers = demo.request(port, path, cookie=cookie)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            for marker in ("DO_NOT_RETAIN", fixture["guest_email"], fixture["event_id"], "event_key"):
                self.assertNotIn(marker.encode(), raw)
            return demo.json.loads(raw)["rows"]

        with tempfile.TemporaryDirectory() as directory:
            with demo.preview(primary, password, inbox_directory=directory) as (guest, staff):
                self.assertEqual(demo.request(guest, "/api/feedback", fixture)[0], 201)
                self.assertEqual(demo.request(guest, "/api/feedback", dict(fixture, property_id=other))[0], 201)
                self.assertEqual(demo.request(staff, primary_path)[0], 401)
                cookie = sign_in(staff)
                read = inbox(staff, primary_path, cookie)
                self.assertEqual(len(read), 1)
                item = read[0]
                self.assertEqual((item["property_id"], item["status"], item["rating"], item["language"]),
                                 (primary, "open", 2, "hr"))
                path = primary_path + "/" + item["id"]
                progress = {"status": "in_progress", "revision": 0}
                resolved = {"status": "resolved", "revision": 0}
                self.assertEqual(demo.request(staff, path, progress)[0], 401)
                self.assertEqual(demo.request(staff, other_path, cookie=cookie)[0], 404)
                self.assertEqual(demo.request(staff, other_path+"/"+item["id"], progress, cookie)[0], 404)
                self.assertEqual(demo.request(staff, path, progress, cookie, origin="https://invalid.example")[0], 403)
                for bad in (dict(progress, revision=True), dict(progress, status="invalid"),
                            dict(progress, property_id=other)):
                    self.assertEqual(demo.request(staff, path, bad, cookie)[0], 400)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    codes = list(pool.map(lambda data: demo.request(staff, path, data, cookie)[0], (progress, resolved)))
                self.assertCountEqual(codes, [200, 409])
                latest = inbox(staff, primary_path, cookie)[0]
                self.assertEqual(latest["revision"], 1)
                self.assertEqual(latest["updated_by"], "demo_staff")
                self.assertTrue(latest["updated_at"])
                self.assertEqual(demo.request(staff, path, {"status": "resolved", "revision": 1}, cookie)[0], 200)
                saved = inbox(staff, primary_path, cookie)[0]
                self.assertEqual(saved["status"], "resolved")
                self.assertEqual(demo.request(staff, "/api/logout", {}, cookie)[0], 200)
                self.assertEqual(demo.request(staff, path, progress, cookie)[0], 401)

            with demo.preview(other, password, inbox_directory=directory) as (_, staff):
                second_cookie = sign_in(staff)
                self.assertEqual(inbox(staff, other_path, second_cookie)[0]["status"], "open")
                self.assertEqual(demo.request(staff, other_path+"/"+saved["id"], progress, second_cookie)[0], 404)
                self.assertEqual(demo.request(staff, primary_path, cookie=second_cookie)[0], 404)

            with demo.preview(primary, password, inbox_directory=directory) as (guest, staff):
                self.assertEqual(demo.request(staff, primary_path, cookie=cookie)[0], 401)
                self.assertEqual(inbox(staff, primary_path, sign_in(staff)), [saved])
                result, raw, _ = demo.request(guest, "/api/feedback", fixture)
                self.assertEqual((result, demo.json.loads(raw)["status"]), (200, "linked_duplicate"))
                self.assertEqual(demo.request(staff, path, {"status": "open", "revision": saved["revision"]},
                                              sign_in(staff))[0], 200)

    def test_cleanup_and_no_operator_store(self):
        with tempfile.TemporaryDirectory() as parent:
            created=[]
            real=demo.tempfile.TemporaryDirectory
            def temp(*args,**kwargs):
                obj=real(*args,dir=parent,**kwargs)
                created.append(Path(obj.name))
                return obj
            with patch.object(demo.tempfile,"TemporaryDirectory",side_effect=temp), patch.object(demo.portal,"DEFAULT_ACCOUNTS",Path(parent)/"operator.sqlite3"):
                with demo.preview("villa_adriatic_01","fictional-password-123") as (gp,sp):
                    self.assertNotEqual(gp,sp)
                    self.assertTrue((created[0]/"staff.sqlite3").exists())
                    self.assertTrue((created[0]/"inbox.sqlite3").exists())
                    self.assertFalse((Path(parent)/"operator.sqlite3").exists())
                self.assertFalse(created[0].exists())
                for port in (gp,sp):
                    with self.assertRaises(OSError):
                        demo.request(port,"/")

    def test_port_conflict_cleans_up(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1",0))
            busy.listen()
            with self.assertRaises(OSError):
                with demo.preview("villa_adriatic_01","fictional-password-123",staff_port=busy.getsockname()[1]):
                    self.fail("Never start a partially bound preview")

    def test_invalid_inputs(self):
        for prop,password in (("unknown","fictional-password-123"),("villa_adriatic_01","short")):
            with self.assertRaises(ValueError):
                with demo.preview(prop,password):
                    self.fail("Invalid preview must not start")

if __name__=="__main__":
    unittest.main()
