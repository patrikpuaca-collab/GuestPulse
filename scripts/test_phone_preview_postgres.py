#!/usr/bin/env python3
"""Exercise the HTTPS phone routes using only the dedicated synthetic database."""
import argparse
import ipaddress
import json
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard.portal import staff_tls_context
from pilot import demo, phone_preview
from pilot.postgres_phone import PhonePostgresStore
from pilot.qr_cards import link

PROPERTY = "villa_adriatic_01"
OTHER_PROPERTY = "hotel_lavanda"
INBOX = f"/api/properties/{PROPERTY}/inbox"


def check(tls, client_tls, store, restart, browser_check=False):
    password, assignee_password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    interface = ipaddress.IPv4Interface("127.0.0.1/24")

    def preview():
        return phone_preview.phone_preview(interface, 0, PROPERTY, password, tls,
                                           store=store, assignee_password=assignee_password)

    def request(base, path, expected, body=None, cookie=None):
        status, response, headers = demo.request(urlsplit(base).port, path, body, cookie, client_tls=client_tls)
        assert status == expected, (path, status, expected)
        return response, headers

    def login(base, staff, staff_password):
        _, headers = request(base, "/api/login", 200, {"username": staff, "password": staff_password})
        cookie = headers["Set-Cookie"]
        assert "Secure" in cookie.split("; ") and "HttpOnly" in cookie.split("; ")
        return cookie.split(";", 1)[0]

    def listing(base, cookie):
        raw, headers = request(base, INBOX, 200, cookie=cookie)
        assert headers["Cache-Control"] == "no-store"
        assert b"@example.invalid" not in raw and b"Fictional QR test comment" not in raw
        data = json.loads(raw)
        assert data["assignable_staff"] == ["demo_frontdesk", "demo_staff"]
        assert not data["delivery_operator"]
        return {row["id"]: row for row in data["rows"]}

    with patch.object(phone_preview, "lan_interface", return_value=interface):
        with preview() as base:
            target = urlsplit(link(base, PROPERTY))
            request(base, target.path + "?" + target.query, 200)
            property_data, _ = request(base, "/api/properties", 200)
            assert set(json.loads(property_data)["properties"]) == {PROPERTY}
            request(base, INBOX, 401)
            cookie = login(base, "demo_staff", password)
            before = listing(base, cookie)
            feedback = dict(property_id=PROPERTY, event_id=str(uuid4()), rating=2, language="hr",
                            feedback_text="Fictional QR test comment", guest_email="",
                            contact_consent=False, review_invite_consent=False)
            request(base, "/api/feedback", 400, dict(feedback, property_id=OTHER_PROPERTY))
            request(base, "/api/feedback", 400, dict(feedback, contact_consent=True, guest_email="test@example.com"))
            request(base, "/api/feedback", 201, feedback)
            duplicate, _ = request(base, "/api/feedback", 200, feedback)
            assert json.loads(duplicate)["status"] == "linked_duplicate"
            entries = listing(base, cookie)
            item, = entries.keys() - before.keys()
            assert (entries[item]["status"], entries[item]["revision"], entries[item]["flagged"]) == ("open", 0, True)
            assert store.history(OTHER_PROPERTY, item, None) is None
            assert store.assign(OTHER_PROPERTY, item, 0, "demo_frontdesk", "demo_staff") == "missing"
            item_route = INBOX + "/" + item
            summary, _ = request(base, "/api/summary", 200, cookie=cookie)
            assert any(row["rating"] == 2 for row in json.loads(summary)["rows"])
            request(base, f"/api/properties/{OTHER_PROPERTY}/inbox/{item}/history", 404, cookie=cookie)
            request(base, item_route + "/assignment", 400, {"assignee": "other_property_staff", "revision": 0}, cookie)
            request(base, item_route + "/assignment", 200, {"assignee": "demo_frontdesk", "revision": 0}, cookie)
            request(base, item_route, 409, {"status": "in_progress", "revision": 0}, cookie)
            frontdesk = login(base, "demo_frontdesk", assignee_password)
            request(base, item_route, 200, {"status": "in_progress", "revision": 1}, frontdesk)
            request(base, item_route, 200, {"status": "resolved", "revision": 2}, frontdesk)
            history, _ = request(base, item_route + "/history", 200, cookie=cookie)
            rows = json.loads(history)["rows"]
            assert [(r["revision"], r["previous_status"], r["status"], r["changed_by"]) for r in rows] == [
                (3, "in_progress", "resolved", "demo_frontdesk"), (2, "open", "in_progress", "demo_frontdesk"),
            ]

        restart()
        with preview() as base:
            request(base, INBOX, 401, cookie=cookie)
            new_cookie = login(base, "demo_staff", password)
            persisted = listing(base, new_cookie)[item]
            assert (persisted["assigned_to"], persisted["status"], persisted["revision"]) == ("demo_frontdesk", "resolved", 3)
            after, _ = request(base, item_route + "/history", 200, cookie=new_cookie)
            assert json.loads(after)["rows"] == rows
            duplicate, _ = request(base, "/api/feedback", 200, feedback)
            assert json.loads(duplicate)["status"] == "linked_duplicate"
            if browser_check:
                subprocess.run(
                    ["node", str(ROOT / "scripts" / "test_phone_preview_browser.cjs")],
                    cwd=ROOT, timeout=160, check=True, encoding="utf-8",
                    input=json.dumps({"origin": base, "guestUrl": link(base, PROPERTY),
                                      "passwords": {"demo_staff": password, "demo_frontdesk": assignee_password}}),
                )


def restart_compose():
    compose = ["docker", "compose", *PhonePostgresStore.compose_options]
    subprocess.run(compose + ["restart", "postgres"], cwd=ROOT, timeout=60, check=True)
    subprocess.run(compose + ["up", "-d", "--wait", "--wait-timeout", "60", "postgres"],
                   cwd=ROOT, timeout=75, check=True)


def run(store, restart, browser_check=False):
    with tempfile.TemporaryDirectory() as directory:
        config, cert, key = (Path(directory) / file for file in ("tls.cnf", "lan.pem", "lan.key"))
        config.write_text("[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=local\n"
                          "[dn]\nCN=localhost\n[local]\nsubjectAltName=IP:127.0.0.1\n", encoding="ascii")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-config", str(config), "-out", str(cert), "-keyout", str(key)],
                       capture_output=True, timeout=20, check=True)
        check(staff_tls_context(cert, key), ssl.create_default_context(cafile=str(cert)), store, restart, browser_check)
    print("PASS HTTPS guest QR, duplicate protection, staff assignment, status history and restart persistence")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-check", action="store_true", help="also test Chromium and WebKit phone viewports")
    run(PhonePostgresStore(), restart_compose, parser.parse_args().browser_check)
