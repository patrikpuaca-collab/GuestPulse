import csv
import datetime as dt
import io
import http.client
import json
import os
import sqlite3
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import portal
from dashboard import postgres_inbox

PASSWORD="synthetic-test-password-2026"

class AccountTests(unittest.TestCase):
    def test_delivery_operator_grants_require_editor_and_stay_revoked(self):
        primary, other = "villa_adriatic_01", "hotel_lavanda"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"accounts.sqlite3"
            accounts = portal.Accounts(path, create=True)
            accounts.create("fictional_staff", primary, PASSWORD)
            with self.assertRaises(ValueError):
                accounts.set_delivery_operator("fictional_staff", other, enabled=True)
            accounts.set_delivery_operator("fictional_staff", primary, enabled=True)
            accounts.update_property_access("fictional_staff", other, grant=True, role="editor")
            accounts.set_delivery_operator("fictional_staff", other, enabled=True)
            with portal.Accounts(path).delivery_operator_access("fictional_staff", primary) as allowed:
                self.assertTrue(allowed)
            accounts.update_property_access("fictional_staff", other, grant=False)
            accounts.update_property_access("fictional_staff", other, grant=True)
            with accounts.delivery_operator_access("fictional_staff", other) as allowed:
                self.assertFalse(allowed)
            accounts.set_property_role("fictional_staff", primary, "viewer")
            with self.assertRaises(ValueError):
                accounts.set_delivery_operator("fictional_staff", primary, enabled=True)
            accounts.set_property_role("fictional_staff", primary, "editor")
            with accounts.delivery_operator_access("fictional_staff", primary) as allowed:
                self.assertFalse(allowed)

    def test_inbox_roles_upgrade_and_remain_property_specific(self):
        primary, secondary = "villa_adriatic_01", "hotel_lavanda"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"accounts.sqlite3"
            path.touch(mode=0o600)
            with portal.closing(sqlite3.connect(path)) as db, db:
                db.executescript("""CREATE TABLE accounts(
                    username TEXT PRIMARY KEY, property_id TEXT NOT NULL, salt BLOB NOT NULL,
                    verifier BLOB NOT NULL, active INTEGER NOT NULL);
                    CREATE TABLE additional_property_access(
                    username TEXT NOT NULL REFERENCES accounts(username), property_id TEXT NOT NULL,
                    PRIMARY KEY (username, property_id));""")
                db.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, 1)",
                           ("legacy_staff", primary, b"x", b"y"))
                db.execute("INSERT INTO additional_property_access VALUES (?, ?)", ("legacy_staff", secondary))
            accounts = portal.Accounts(path)
            self.assertEqual(accounts.staff_for(primary), {"legacy_staff": "editor"})
            self.assertEqual(accounts.staff_for(secondary), {"legacy_staff": "editor"})
            accounts.set_property_role("legacy_staff", primary, "viewer")
            self.assertEqual(accounts.staff_for(primary), {"legacy_staff": "viewer"})
            self.assertEqual(accounts.staff_for(secondary), {"legacy_staff": "editor"})
            accounts.update_property_access("legacy_staff", secondary, grant=True, role="viewer")
            accounts.update_property_access("legacy_staff", secondary, grant=True)
            self.assertEqual(portal.Accounts(path).staff_for(secondary), {"legacy_staff": "viewer"})
            accounts.update_property_access("legacy_staff", secondary, grant=False)
            self.assertEqual(accounts.staff_for(secondary), {})
            with self.assertRaises(ValueError):
                accounts.set_property_role("legacy_staff", secondary, "editor")

    def test_postgres_inbox_uses_fixed_property_login_and_scoped_response(self):
        inbox = postgres_inbox.PostgresInbox()
        prop = "hotel_lavanda"
        with patch.object(postgres_inbox.subprocess, "run") as process:
            process.return_value.stdout = "[]"
            self.assertEqual(inbox.entries(prop), [])
            command = process.call_args.args[0]
            self.assertEqual(command[command.index("-U")+1], "guestpulse_inbox_hotel_lavanda")
            self.assertIn("/var/run/postgresql", command)
            self.assertIn("SELECT guestpulse.inbox_entries();", process.call_args.kwargs["input"])
            process.return_value.stdout = json.dumps([
                dict.fromkeys(postgres_inbox.FIELDS) | {"property_id": "villa_adriatic_01"},
            ])
            with self.assertRaises(ValueError):
                inbox.entries(prop)
            process.reset_mock()
            with self.assertRaises(ValueError):
                inbox.entries("unknown")
            process.assert_not_called()

    def test_password_storage_and_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"accounts.sqlite3"
            accounts=portal.Accounts(path,create=True)
            accounts.create("fictional_staff","villa_adriatic_01",PASSWORD)
            accounts.create("second_staff","hotel_lavanda",PASSWORD)
            a=accounts.lookup("fictional_staff");b=accounts.lookup("second_staff")
            self.assertNotEqual(a[1],b[1]);self.assertNotEqual(a[2],b[2])
            self.assertNotIn(PASSWORD.encode(),path.read_bytes())
            self.assertTrue(accounts.verify("fictional_staff",PASSWORD))
            self.assertFalse(accounts.verify("fictional_staff","wrong"))
            self.assertFalse(accounts.verify("unknown_user",PASSWORD))
            with self.assertRaises(sqlite3.IntegrityError):
                accounts.create("fictional_staff","hotel_lavanda",PASSWORD)
            with self.assertRaises(ValueError):
                accounts.create("test","unknown",PASSWORD)
            accounts.disable("fictional_staff")
            self.assertFalse(accounts.verify("fictional_staff",PASSWORD))
            if os.name=="posix":self.assertEqual(path.stat().st_mode&0o777,0o600)

    def test_store_rejects_repo_path(self):
        with self.assertRaises(ValueError):
            portal.Accounts(portal.PROJECT/"accounts.sqlite3",create=True)

    def test_existing_database_upgrades_without_changing_primary_access(self):
        primary = "villa_adriatic_01"
        secondary = "hotel_lavanda"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"accounts.sqlite3"
            original = portal.Accounts(path, create=True)
            original.create("fictional_staff", primary, PASSWORD)
            with portal.closing(original.connect()) as db, db:
                db.execute("DROP TABLE additional_property_access")
            upgraded = portal.Accounts(path)
            self.assertTrue(upgraded.verify("fictional_staff", PASSWORD))
            self.assertEqual(upgraded.properties_for("fictional_staff"), (primary,))
            with self.assertRaises(ValueError):
                upgraded.update_property_access("unknown_user", secondary, grant=True)
            with self.assertRaises(ValueError):
                upgraded.update_property_access("fictional_staff", primary, grant=False)
            for _ in range(2):
                upgraded.update_property_access("fictional_staff", secondary, grant=True)
            self.assertEqual(portal.Accounts(path).properties_for("fictional_staff"), (primary, secondary))

    def test_sessions_expire_and_revoke(self):
        now=[0.0]
        sessions=portal.Sessions(ttl=10,capacity=2,clock=lambda:now[0])
        one=sessions.create("one");two=sessions.create("two")
        self.assertEqual(sessions.get(one),"one")
        self.assertNotIn(one,sessions.entries)
        with self.assertRaises(OverflowError):sessions.create("three")
        sessions.revoke(one);self.assertIsNone(sessions.get(one))
        now[0]=10;self.assertIsNone(sessions.get(two))
        self.assertEqual(len(sessions.entries),0)

class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.accounts=portal.Accounts(Path(cls.tmp.name)/"accounts.sqlite3",create=True)
        cls.accounts.create("villa_staff","villa_adriatic_01",PASSWORD)
        cls.accounts.create("lavanda_staff","hotel_lavanda",PASSWORD)
        cls.accounts.create("disabled_staff","marina_boutique",PASSWORD)
        cls.http=portal.PortalServer(("127.0.0.1",0),cls.accounts)
        cls.port=cls.http.server_address[1]
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.thread.join();cls.tmp.cleanup()

    def setUp(self):
        self.http.login_budget=portal.RateBudget(30)
        self.http.sessions=portal.Sessions()

    def req(self,path,body=None,cookie=None,headers=None):
        h={}
        if body is not None:h.update({"Origin":f"http://127.0.0.1:{self.port}","Content-Type":"application/json"})
        if cookie:h["Cookie"]=cookie
        h.update(headers or {})
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            conn.request("GET" if body is None else "POST",path,body=json.dumps(body) if body is not None else None,headers=h)
            r=conn.getresponse();raw=r.read()
            return r.status,raw,dict(r.getheaders())
        finally:conn.close()

    def sign_in(self,username="villa_staff",password=PASSWORD):
        status,body,headers=self.req("/api/login",{"username":username,"password":password})
        self.assertEqual(status,200)
        self.assertNotIn(b"gp_portal_session",body)
        self.assertIn("HttpOnly",headers["Set-Cookie"]);self.assertIn("SameSite=Strict",headers["Set-Cookie"])
        self.assertEqual(headers["Cache-Control"],"no-store")
        return headers["Set-Cookie"].split(";",1)[0]

    def test_no_session_no_data_and_no_unprotected_routes(self):
        with patch.object(portal,"summary") as mock:
            self.assertEqual(self.req("/api/summary")[0],401)
            self.assertEqual(self.req("/api/me")[0],401)
            mock.assert_not_called()
        for path in ("/server.py","/portal.py","/.env","/api/monthly","/api/properties","/assistant.html"):
            self.assertEqual(self.req(path)[0],404)
        for path in ("/","/portal.js","/portal.css"):
            self.assertEqual(self.req(path)[0],200)

    def test_staff_app_manifest_and_icons_are_public_assets(self):
        status, page, _ = self.req("/")
        self.assertEqual(status, 200)
        self.assertIn(b'href="/staff.webmanifest"', page)
        status, body, headers = self.req("/staff.webmanifest")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/manifest+json")
        manifest = json.loads(body)
        self.assertEqual((manifest["start_url"], manifest["scope"], manifest["display"]), ("/", "/", "standalone"))
        for size in (180, 192, 512):
            status, image, headers = self.req(f"/staff-{size}.png")
            self.assertEqual((status, headers["Content-Type"]), (200, "image/png"))
            self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", image[16:24]), (size, size))
        for path in ("/staff-sw.js", "/staff-install.js"):
            status, _, headers = self.req(path)
            self.assertEqual((status, headers["Cache-Control"]), (200, "no-store"))
        self.assertEqual(self.req("/api/me")[0], 401)

    def test_cross_property_isolation(self):
        a,b=self.sign_in(),self.sign_in("lavanda_staff")
        for cookie,prop in ((a,"villa_adriatic_01"),(b,"hotel_lavanda")):
            status,raw,_=self.req("/api/summary",cookie=cookie)
            self.assertEqual(status,200);data=json.loads(raw)
            self.assertEqual(data["property_id"],prop)
            self.assertTrue(data["rows"]);self.assertTrue(all(r["property_id"]==prop for r in data["rows"]))
            self.assertTrue(all(set(r)==portal.ROW_FIELDS for r in data["rows"]))
            self.assertEqual(self.req("/api/summary?property_id=marina_boutique",cookie=cookie)[0],404)
            self.assertEqual(self.req("/api/summary",{"property_id":"marina_boutique"},cookie=cookie)[0],404)
        with patch.object(portal,"demo_rows",return_value=portal.demo_rows("marina_boutique")):
            self.assertEqual(self.req("/api/summary",cookie=a)[0],503)

    def test_report_access_and_ranges(self):
        with patch.object(portal,"summary") as mock:
            self.assertEqual(self.req("/api/report.csv?days=7")[0],401)
            mock.assert_not_called()
        for username,prop in (("villa_staff","villa_adriatic_01"),("lavanda_staff","hotel_lavanda")):
            cookie=self.sign_in(username)
            summary=json.loads(self.req("/api/summary",cookie=cookie)[1])
            for days in (7,30,90):
                status,body,headers=self.req(f"/api/report.csv?days={days}",cookie=cookie)
                self.assertEqual(status,200)
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertEqual(headers["Content-Type"],"text/csv; charset=utf-8")
                end=dt.date.fromisoformat(summary["as_of"])
                start=end-dt.timedelta(days=days-1)
                self.assertEqual(headers["Content-Disposition"],f'attachment; filename="guestpulse-{prop}-fictional-{start}-{end}.csv"')
                rows=list(csv.DictReader(io.StringIO(body.decode())))
                self.assertEqual([r["date_utc"] for r in rows],[(start+dt.timedelta(days=i)).isoformat() for i in range(days)])
                for row in rows:
                    source=[r for r in summary["rows"] if r["day"]==row["date_utc"]]
                    total=sum(r["count"] for r in source)
                    self.assertEqual(row["data_mode"],"fictional")
                    self.assertEqual(int(row["feedback_count"]),total)
                    self.assertEqual(row["average_rating"],f'{sum(r["rating"]*r["count"] for r in source)/total:.2f}' if total else "")
                    for field,key in (("urgent_flags","urgent"),("escalation_flags","escalated"),("review_eligible","eligible")):
                        self.assertEqual(int(row[field]),sum(r["count"] for r in source if r[key]))
                    for rating in range(1,6):
                        self.assertEqual(int(row[f"rating_{rating}"]),sum(r["count"] for r in source if r["rating"]==rating))
                    for field,value in (("positive","happy"),("neutral","neutral"),("negative","unhappy")):
                        self.assertEqual(int(row[field]),sum(r["count"] for r in source if r["sentiment"]==value))
                for forbidden in ("guest_name","email","feedback_text",username,prop):
                    self.assertNotIn(forbidden,body.decode())
            for path in ("/api/report.csv","/api/report.csv?days=8","/api/report.csv?days=7&property_id=marina_boutique","/api/report.csv?days=7&days=30"):
                self.assertEqual(self.req(path,cookie=cookie)[0],404)
            self.req("/api/logout",{},cookie=cookie)
            self.assertEqual(self.req("/api/report.csv?days=7",cookie=cookie)[0],401)

    def test_additional_property_scope_and_revocation(self):
        primary = "villa_adriatic_01"
        secondary = "hotel_lavanda"
        secondary_path = f"/api/properties/{secondary}"
        cookie = self.sign_in()
        self.assertEqual(self.req(secondary_path+"/summary")[0], 401)
        with patch.object(portal, "summary") as source:
            self.assertEqual(self.req(secondary_path+"/summary", cookie=cookie)[0], 404)
            self.assertEqual(self.req(secondary_path+"/report.csv?days=7", cookie=cookie)[0], 404)
            source.assert_not_called()
        self.accounts.update_property_access("villa_staff", secondary, grant=True)
        try:
            me = json.loads(self.req("/api/me", cookie=cookie)[1])
            self.assertEqual([p["id"] for p in me["properties"]], [primary, secondary])
            for prop in (primary, secondary):
                status, raw, _ = self.req(f"/api/properties/{prop}/summary", cookie=cookie)
                self.assertEqual(status, 200)
                snapshot = json.loads(raw)
                self.assertEqual(snapshot["property_id"], prop)
                self.assertTrue(snapshot["rows"])
                self.assertTrue(all(row["property_id"] == prop for row in snapshot["rows"]))
                status, _, headers = self.req(f"/api/properties/{prop}/report.csv?days=7", cookie=cookie)
                self.assertEqual(status, 200)
                self.assertIn(f"guestpulse-{prop}-fictional-", headers["Content-Disposition"])
            self.assertEqual(self.req("/api/properties/marina_boutique/summary", cookie=cookie)[0], 404)
            self.assertEqual(self.req(secondary_path+"/report.csv?days=7&days=30", cookie=cookie)[0], 404)
        finally:
            self.accounts.update_property_access("villa_staff", secondary, grant=False)
        self.assertEqual(self.req(secondary_path+"/summary", cookie=cookie)[0], 404)
        self.assertEqual(self.req(secondary_path+"/report.csv?days=7", cookie=cookie)[0], 404)
        self.assertEqual(json.loads(self.req("/api/summary", cookie=cookie)[1])["property_id"], primary)

    def test_report_malformed_source_fails_closed(self):
        cookie=self.sign_in()
        good=portal.demo_rows("villa_adriatic_01")[0]
        for field,value in (("property_id","hotel_lavanda"),("day","=malicious@example.test"),("day","2026-02-30"),
                            ("sentiment","=malicious@example.test"),("rating",True),("count",-1),
                            ("urgent","false"),("eligible",1),("count",1.5)):
            with self.subTest(field=field,value=value),patch.object(portal,"demo_rows",return_value=[dict(good,**{field:value})]):
                status,body,headers=self.req("/api/report.csv?days=7",cookie=cookie)
                self.assertEqual(status,503)
                self.assertNotIn("Content-Disposition",headers)
                self.assertNotIn(b"malicious",body)
                self.assertEqual(self.req("/api/summary",cookie=cookie)[0],503)

    def test_report_distinguishes_linked_demo(self):
        prop="villa_adriatic_01"
        row=dict(day="2028-02-29",property_id=prop,rating=5,sentiment="happy",urgent=False,escalated=False,eligible=True,count=2)
        snapshot={"as_of":"2028-03-01","property_id":prop,"mode":"linked-demo","rows":[row]}
        body,filename=portal.report_csv(snapshot,7)
        self.assertIn("-linked-demo-",filename)
        self.assertTrue(all(r["data_mode"]=="linked-demo" for r in csv.DictReader(io.StringIO(body.decode()))))
        with self.assertRaises(ValueError):
            portal.report_csv(dict(snapshot,mode="unverified"),7)

    def test_report_empty_day_and_weighted_average(self):
        prop="villa_adriatic_01"
        row=dict(day="2028-02-29",property_id=prop,rating=5,sentiment="happy",urgent=False,escalated=False,eligible=True,count=2)
        snapshot={"as_of":"2028-03-01","property_id":prop,"mode":"synthetic-live",
                  "rows":[row,dict(row,rating=2,sentiment="unhappy",urgent=True,escalated=True,eligible=False,count=1)]}
        body,filename=portal.report_csv(snapshot,7)
        data=list(csv.DictReader(io.StringIO(body.decode())))
        self.assertIn("synthetic-live",filename)
        self.assertEqual(data[-2]["date_utc"],"2028-02-29")
        self.assertEqual(data[-2]["average_rating"],"4.00")
        self.assertEqual(data[-2]["feedback_count"],"3")
        self.assertEqual(data[-2]["review_eligible"],"2")
        self.assertEqual(data[-1]["average_rating"],"")
        self.assertEqual(data[-1]["feedback_count"],"0")
        self.assertEqual(data[-1]["positive"],"0")

    def test_bad_password_and_origin(self):
        for username in ("villa_staff","unknown_user"):
            code,body,h=self.req("/api/login",{"username":username,"password":"bad"})
            self.assertEqual(code,401);self.assertEqual(json.loads(body)["error"],"Invalid username or password");self.assertNotIn("Set-Cookie",h)
        self.assertEqual(self.req("/api/login",{"username":"villa_staff","password":PASSWORD},headers={"Origin":"https://evil.example"})[0],403)
        self.assertEqual(self.req("/api/summary",headers={"Host":"evil.example"})[0],403)
        self.assertEqual(self.req("/api/summary",headers={"X-Forwarded-For":"127.0.0.1"})[0],403)

    def test_logout_rotation_and_forged_cookies(self):
        a=self.sign_in()
        status,_,headers=self.req("/api/login",{"username":"villa_staff","password":PASSWORD},cookie=a)
        self.assertEqual(status,200);b=headers["Set-Cookie"].split(";",1)[0];self.assertNotEqual(a,b)
        self.assertEqual(self.req("/api/summary",cookie=a)[0],401)
        self.assertEqual(self.req("/api/summary",cookie=b+"; "+b)[0],401)
        self.assertEqual(self.req("/api/summary",cookie="gp_portal_session="+("a"*43))[0],401)
        self.assertEqual(self.req("/api/logout",{},cookie=b,headers={"Origin":"https://evil.example"})[0],403)
        self.assertEqual(self.req("/api/summary",cookie=b)[0],200)
        status,_,headers=self.req("/api/logout",{},cookie=b)
        self.assertEqual(status,200);self.assertIn("Max-Age=0",headers["Set-Cookie"])
        self.assertEqual(self.req("/api/summary",cookie=b)[0],401)

    def test_expired_and_disabled(self):
        now=[0.0];self.http.sessions=portal.Sessions(ttl=10,clock=lambda:now[0])
        a=self.sign_in();now[0]=11;self.assertEqual(self.req("/api/summary",cookie=a)[0],401)
        self.assertEqual(self.req("/api/report.csv?days=7",cookie=a)[0],401)
        b=self.sign_in("disabled_staff");self.accounts.disable("disabled_staff")
        self.assertEqual(self.req("/api/me",cookie=b)[0],401)
        self.assertEqual(self.req("/api/report.csv?days=7",cookie=b)[0],401)

    def test_login_rate_limit(self):
        self.http.login_budget=portal.RateBudget(1)
        self.sign_in();status,_,h=self.req("/api/login",{"username":"villa_staff","password":PASSWORD})
        self.assertEqual(status,429);self.assertIn("Retry-After",h)

    def test_fixed_scoped_sql(self):
        self.assertIn("WHERE property_id = :'property'",portal.SQL)
        for field in ("guest_name","guest_email","feedback_text","booking_id"):
            self.assertNotIn(field,portal.SQL)
        with patch.object(portal.subprocess,"run") as run:
            run.return_value.stdout="[]"
            self.assertEqual(portal.live_rows("hotel_lavanda"),[])
            args=run.call_args.args[0]
            self.assertIn("property=hotel_lavanda",args)
            self.assertEqual(run.call_args.kwargs["input"],portal.SQL)
        with self.assertRaises(ValueError):portal.live_rows("x' OR 1=1")

if __name__=="__main__":unittest.main()
