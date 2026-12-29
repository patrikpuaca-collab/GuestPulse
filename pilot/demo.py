#!/usr/bin/env python3
"""One-command offline GuestPulse preview. No Docker, external services or real data."""
import argparse
from contextlib import contextmanager, ExitStack
import csv
import getpass
import http.client
import io
import json
from pathlib import Path
import secrets
import sqlite3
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
from dashboard import portal

class DemoHandler(guest.Handler):
    # Even if the normal gateway has an environment token, this handler never forwards.
    token = None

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
def preview(property_id, password, guest_port=0, staff_port=0):
    """Provision one disposable account and start both loopback-only services."""
    if property_id not in guest.PROPERTIES or property_id not in portal.PROPERTIES:
        raise ValueError("Invalid fictional property")
    with tempfile.TemporaryDirectory(prefix="guestpulse-demo-") as directory:
        accounts = portal.Accounts(Path(directory)/"staff.sqlite3", create=True)
        accounts.create("demo_staff", property_id, password)
        with ExitStack() as stack:
            # Close the first server if the second cannot bind.
            gp = stack.enter_context(running(guest.BoundedServer(("127.0.0.1", guest_port), DemoHandler)))
            sp = stack.enter_context(running(portal.PortalServer(("127.0.0.1", staff_port), accounts, live=False)))
            yield gp, sp

def request(port, path, body=None, cookie=None):
    headers = {"Accept":"application/json"}
    if body is not None:
        headers.update({"Origin":f"http://127.0.0.1:{port}","Content-Type":"application/json"})
    if cookie:
        headers["Cookie"] = cookie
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
        expect(status==200 and json.loads(body)["mode"]=="demo","guest demo mode")
        expect(guest_get("/feedback?"+urlencode({"property":property_id}))[0]==200,"guest form")
        payload=dict(property_id=property_id,event_id=str(uuid.uuid4()),rating=2,
                     feedback_text="Fictional feedback for test",language="en",guest_email="",
                     review_invite_consent=False,contact_consent=False)
        status,body,_=request(gp,"/api/feedback",payload)
        expect(status==200 and json.loads(body)["status"]=="demo","feedback dry run")
        expect(request(gp,"/api/feedback",dict(payload,property_id="invalid"))[0]==400,"unknown property denial")
        expect(guest_get("/.env")[0]==404,"no private file disclosure")
        expect(staff_get("/api/summary")[0]==401,"staff authentication")
        expect(staff_get("/api/report.csv?days=7")[0]==401,"report authentication")
        status,_,headers=request(sp,"/api/login",{"username":"demo_staff","password":password})
        expect(status==200 and "Set-Cookie" in headers,"staff sign-in")
        cookie=headers["Set-Cookie"].split(";",1)[0]
        status,body,_=staff_get("/api/summary",cookie)
        expect(status==200,"staff analytics")
        snapshot=json.loads(body)
        expect(snapshot["mode"]=="fictional" and snapshot["property_id"]==property_id and
               all(row["property_id"]==property_id for row in snapshot["rows"]),"property scope")
        status,body,headers=staff_get("/api/report.csv?days=7",cookie)
        expect(status==200 and headers.get("Content-Type","").startswith("text/csv"),"CSV export")
        rows=list(csv.DictReader(io.StringIO(body.decode())))
        expect(len(rows)==7 and all(row["data_mode"]=="fictional" for row in rows),"CSV rows")
        expect(staff_get("/api/report.csv?days=7&property_id=invalid",cookie)[0]==404,"property override denial")
        expect(request(sp,"/api/logout",{},cookie)[0]==200,"staff logout")
        expect(staff_get("/api/summary",cookie)[0]==401,"session revocation")
    print("DEMO CHECK PASSED: offline guest form, dry-run feedback, scoped staff analytics, CSV and logout.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--property",choices=sorted(guest.PROPERTIES),default="villa_adriatic_01")
    parser.add_argument("--guest-port",type=int,default=8766)
    parser.add_argument("--staff-port",type=int,default=8767)
    parser.add_argument("--check",action="store_true",help="Run automatic HTTP smoke check, then exit; uses temporary ports")
    args=parser.parse_args()
    try:
        if args.check:
            check(args.property)
            return
        if not (1<=args.guest_port<=65535 and 1<=args.staff_port<=65535 and args.guest_port!=args.staff_port):
            raise ValueError("Choose different valid ports")
        # Never accept a command-line password or allow getpass to echo it.
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            password=getpass.getpass("Choose a temporary demo password (14–128 characters): ")
        with preview(args.property,password,args.guest_port,args.staff_port) as (gp,sp):
            del password
            print(f"Guest form:   http://127.0.0.1:{gp}/feedback?"+urlencode({"property":args.property}))
            print(f"Staff portal: http://127.0.0.1:{sp}/")
            print("Username: demo_staff (use the password you just chose)")
            print("Fictional analytics are independent of guest dry runs; nothing is sent or stored from feedback.")
            print("Press Ctrl+C to stop; the temporary account database is removed.",flush=True)
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        print("\nDemo stopped.")
    except DemoCheckError as error:
        parser.exit(1,str(error)+"\n")
    except (ValueError,OSError,sqlite3.Error,KeyError,AttributeError,TypeError,getpass.GetPassWarning,EOFError):
        parser.exit(1,"Demo could not complete. Check local ports, Python, terminal input and password length. No live services are started.\n")

if __name__=="__main__":
    main()
