#!/usr/bin/env python3
"""One-command offline GuestPulse preview. No Docker, external services or real data."""
import argparse
from contextlib import contextmanager, ExitStack
import csv
from collections import Counter
import datetime as dt
import getpass
from html import escape
import http.client
import io
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode
import uuid
import warnings

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pilot import server as guest
from pilot.inbox import DemoStore
from dashboard import portal

class DemoHandler(guest.Handler):
    # Even if the normal gateway has an environment token, this handler never forwards.
    token = None
    demo_mode = "linked-demo"

    def do_GET(self):
        if self.path not in ("/", "/landing.css"):
            return super().do_GET()
        if not self.local():
            return
        if self.path == "/landing.css":
            self.send(200, (guest.ROOT/"landing.css").read_bytes(), "text/css; charset=utf-8")
            return
        prop = self.server.property_id
        links = {
            "property_name": guest.PROPERTIES[prop]["name"],
            "guest_url": "/feedback?" + urlencode({"property": prop}),
            "staff_url": f"{'https' if self.is_https else 'http'}://127.0.0.1:{self.server.staff_port}/",
        }
        page = (guest.ROOT/"landing.html").read_text(encoding="utf-8")
        for field, value in links.items():
            page = page.replace("{{" + field + "}}", escape(value, quote=True))
        self.send(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def demo_feedback(self,event):
        try:
            status=self.server.store.accept(event)
        except (sqlite3.Error, OSError, ValueError, subprocess.SubprocessError):
            self.send(503, {"error":"Feedback storage unavailable"})
            return
        if status=="full":
            self.send(409,{"status":"linked_full","error":"Demo capacity reached."})
        else:
            self.send(201 if status=="linked_demo" else 200,{"status":status})

class DemoPortalHandler(portal.PortalHandler):
    """Reuse the portal's authentication and assets; change only the analytics source."""
    def data_mode(self):
        return "linked-demo"

    def property_snapshot(self, prop):
        end = dt.datetime.now(dt.timezone.utc).date()
        rows = self.server.inbox.analytics(prop, end-dt.timedelta(days=89), end+dt.timedelta(days=1))
        return {"property_id": prop, "property_name": portal.PROPERTIES[prop]["name"],
                "mode": self.data_mode(), "as_of": end.isoformat(), "rows": rows}

class DemoPortalServer(guest.BoundedServer):
    def __init__(self,address,accounts,store,*,tls_context=None,handler=DemoPortalHandler):
        self.accounts=accounts
        self.inbox=store
        self.sessions=portal.Sessions()
        self.live=False
        self.login_budget=guest.RateBudget(12)
        super().__init__(address,handler,max_workers=4,tls_context=tls_context)

@contextmanager
def running(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join()

@contextmanager
def preview(property_id, password, guest_port=0, staff_port=0, *, inbox_directory=None, tls_context=None):
    """Provision one disposable account and start both loopback-only services."""
    if property_id not in guest.PROPERTIES or property_id not in portal.PROPERTIES:
        raise ValueError("Invalid fictional property")
    with tempfile.TemporaryDirectory(prefix="guestpulse-demo-") as directory:
        accounts = portal.Accounts(Path(directory)/"staff.sqlite3", create=True)
        accounts.create("demo_staff", property_id, password)
        with ExitStack() as stack:
            store=DemoStore(inbox_directory or directory, persistent=inbox_directory is not None)
            sp=stack.enter_context(running(DemoPortalServer(("127.0.0.1", staff_port),accounts,store,
                                                           tls_context=tls_context)))
            guest_server=guest.BoundedServer(("127.0.0.1", guest_port),DemoHandler,tls_context=tls_context)
            guest_server.store=store
            guest_server.property_id=property_id
            guest_server.staff_port=sp
            gp=stack.enter_context(running(guest_server))
            yield gp, sp

def request(port, path, body=None, cookie=None, *, origin=None, client_tls=None):
    headers = {"Accept":"application/json"}
    if body is not None:
        scheme = "https" if client_tls else "http"
        headers.update({"Origin":origin or f"{scheme}://127.0.0.1:{port}","Content-Type":"application/json"})
    if cookie:
        headers["Cookie"] = cookie
    if client_tls is not None:
        conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=5, context=client_tls)
    else:
        conn = http.client.HTTPConnection("127.0.0.1",port,timeout=5)
    try:
        conn.request("GET" if body is None else "POST", path,
                     None if body is None else json.dumps(body), headers)
        res=conn.getresponse()
        data=res.read(500001)
        if len(data)>500000:
            raise ValueError("Unexpected response size")
        return res.status,data,dict(res.getheaders())
    finally:
        conn.close()

class DemoCheckError(ValueError):
    pass

def expect(condition, label):
    if not condition:
        raise DemoCheckError("Demo check failed: "+label)

def check(property_id):
    """Exercise guest and staff HTTP flows without touching operator accounts."""
    password=secrets.token_urlsafe(24)
    with preview(property_id,password) as (gp,sp):
        def guest_get(path): return request(gp,path)
        def staff_get(path,cookie=None): return request(sp,path,cookie=cookie)
        status,body,_=guest_get("/api/properties")
        expect(status==200 and json.loads(body)["mode"]=="linked-demo","guest demo mode")
        status,body,_=guest_get("/")
        expect(status==200 and f'href="http://127.0.0.1:{sp}/"'.encode() in body and
               f'href="/feedback?property={property_id}"'.encode() in body and
               b"{{" not in body and guest_get("/landing.css")[0]==200,"local landing page and configured links")
        expect(guest_get("/feedback?"+urlencode({"property":property_id}))[0]==200,"guest form")
        # Test all ratings and both independent consent switches through real HTTP.
        # Every event is fictional; no upstream service is needed or called.
        expected = Counter()
        marker = "Fictional demo privacy marker"
        email = "demo-check@example.invalid"
        payload = None
        for rating in range(1,6):
            for invite in (False,True):
                for contact in (False,True):
                    event=dict(property_id=property_id,event_id=str(uuid.uuid4()),rating=rating,
                               feedback_text=marker,language="en",guest_email=email if invite or contact else "",
                               review_invite_consent=invite,contact_consent=contact)
                    status,body,_=request(gp,"/api/feedback",event)
                    expect(status==201 and json.loads(body)["status"]=="linked_demo",
                           f"feedback ingestion: rating={rating}, invite={invite}, contact={contact}")
                    sentiment="unhappy" if rating<=2 else "happy" if rating>=4 else "neutral"
                    expected[(rating,sentiment,False,rating<=2,invite)]+=1
                    if payload is None:
                        payload=event
        expect(payload is not None,"at least one test submission")
        # A retry cannot change the rating or opt-in decision of the accepted event.
        for retry in (payload,dict(payload,rating=5,review_invite_consent=True,guest_email=email)):
            status,body,_=request(gp,"/api/feedback",retry)
            expect(status==200 and json.loads(body)["status"]=="linked_duplicate","duplicate suppression")
        other=next(p for p in guest.PROPERTIES if p!=property_id)
        expect(request(gp,"/api/feedback",dict(payload,property_id=other))[0]==201,"second property ingestion")
        expect(request(gp,"/api/feedback",dict(payload,property_id="invalid"))[0]==400,"unknown property denial")
        expect(guest_get("/.env")[0]==404,"no private file disclosure")
        expect(staff_get("/api/summary")[0]==401,"staff authentication")
        expect(staff_get("/api/report.csv?days=7")[0]==401,"report authentication")
        status,_,headers=request(sp,"/api/login",{"username":"demo_staff","password":password})
        expect(status==200 and "Set-Cookie" in headers,"staff sign-in")
        cookie=headers["Set-Cookie"].split(";",1)[0]
        status,body,_=staff_get("/api/me",cookie)
        expect(status==200 and json.loads(body)["mode"]=="linked-demo","linked analytics source on sign-in")
        status,body,_=staff_get("/api/summary",cookie)
        expect(status==200,"staff analytics")
        snapshot=json.loads(body)
        expect(snapshot["mode"]=="linked-demo" and snapshot["property_id"]==property_id and
               all(row["property_id"]==property_id for row in snapshot["rows"]),"property scope")
        actual=Counter()
        for row in snapshot["rows"]:
            expect(set(row)==portal.ROW_FIELDS,"aggregate fields only")
            key=tuple(row[k] for k in ("rating","sentiment","urgent","escalated","eligible"))
            actual[key]+=row["count"]
        expect(actual==expected,"rating-independent invitation eligibility, rating-only triage and property scope")
        private_markers=(marker.encode(),email.encode(),payload["event_id"].encode())
        expect(all(value not in body for value in private_markers),"summary omits input identifiers and text")
        status,body,_=staff_get(f"/api/properties/{property_id}/inbox",cookie)
        expect(status==200 and all(value not in body for value in private_markers),"private feedback inbox")
        entries=json.loads(body)["rows"]
        expect(len(entries)==20 and all(row["property_id"]==property_id and row["status"]=="open" for row in entries),
               "inbox has one open entry per accepted property rating")
        for days in (7,30,90):
            status,body,headers=staff_get(f"/api/report.csv?days={days}",cookie)
            expect(status==200 and headers.get("Content-Type","").startswith("text/csv"),"CSV export")
            expect(headers.get("Cache-Control")=="no-store","private report caching")
            expect(headers.get("Content-Disposition","").startswith(f'attachment; filename="guestpulse-{property_id}-linked-demo-'),"linked report filename")
            expect(all(value not in body for value in private_markers),"CSV omits input identifiers and text")
            rows=list(csv.DictReader(io.StringIO(body.decode())))
            expect(len(rows)==days and all(row["data_mode"]=="linked-demo" for row in rows),"CSV rows")
            totals={field:sum(int(row[field]) for row in rows) for field in
                    ("feedback_count","review_eligible","escalation_flags","urgent_flags","positive","neutral","negative",
                     *(f"rating_{r}" for r in range(1,6)))}
            expect(totals=={"feedback_count":20,"review_eligible":10,"escalation_flags":8,"urgent_flags":0,
                            "positive":8,"neutral":4,"negative":8,**{f"rating_{r}":4 for r in range(1,6)}},
                   f"{days}-day CSV reconciles all rating, triage and eligibility totals")
        expect(staff_get("/api/report.csv?days=7&property_id=invalid",cookie)[0]==404,"property override denial")
        expect(request(sp,"/api/logout",{},cookie)[0]==200,"staff logout")
        expect(staff_get("/api/summary",cookie)[0]==401,"session revocation")
    print("DEMO CHECK PASSED: 20 rating/consent cases, duplicate suppression, scoped inbox, private 7/30/90-day CSV and logout.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--property",choices=sorted(guest.PROPERTIES),default="villa_adriatic_01")
    parser.add_argument("--guest-port",type=int,default=8766)
    parser.add_argument("--staff-port",type=int,default=8767)
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument("--check",action="store_true",help="Run automatic HTTP smoke check, then exit; uses temporary ports")
    storage.add_argument("--inbox-directory", type=Path, help="Keep synthetic inbox entries and follow-up status in a private directory outside the repository")
    parser.add_argument("--tls-cert", type=Path, help="Certificate for both local demo servers")
    parser.add_argument("--tls-key", type=Path, help="Private key outside the repository")
    args=parser.parse_args()
    try:
        if args.check:
            if args.tls_cert or args.tls_key:
                parser.error("--check uses the standard loopback HTTP smoke test")
            check(args.property)
            return
        if not (1<=args.guest_port<=65535 and 1<=args.staff_port<=65535 and args.guest_port!=args.staff_port):
            raise ValueError("Choose different valid ports")
        tls_context = portal.staff_tls_context(args.tls_cert, args.tls_key)
        scheme = "https" if tls_context else "http"
        # Never accept a command-line password or allow getpass to echo it.
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            password=getpass.getpass("Choose a temporary demo password (14–128 characters): ")
        with preview(args.property,password,args.guest_port,args.staff_port,
                     inbox_directory=args.inbox_directory,tls_context=tls_context) as (gp,sp):
            del password
            print(f"Product demo: {scheme}://127.0.0.1:{gp}/")
            print(f"Guest form:   {scheme}://127.0.0.1:{gp}/feedback?"+urlencode({"property":args.property}))
            print(f"Staff portal: {scheme}://127.0.0.1:{sp}/")
            print("Username: demo_staff (use the password you just chose)")
            print("Submit fictional feedback, then refresh the staff portal. The inbox retains rating and follow-up metadata. No emails are sent.")
            print("Inbox data is kept between sessions." if args.inbox_directory else "Inbox data is removed on normal exit.")
            print("Press Ctrl+C to stop; the temporary account database is removed.",flush=True)
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        print("\nDemo stopped.")
    except DemoCheckError as error:
        parser.exit(1,str(error)+"\n")
    except (ValueError,OSError,sqlite3.Error,KeyError,AttributeError,TypeError,getpass.GetPassWarning,EOFError):
        parser.exit(1,"Demo could not complete. Check local ports, password length and private inbox directory permissions.\n")

if __name__=="__main__":
    main()
