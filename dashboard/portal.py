#!/usr/bin/env python3
"""Private, local-only hotel staff portal; synthetic preview, not production auth."""
import argparse
from contextlib import closing, contextmanager
import csv
import io
import datetime as dt
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from http.cookies import SimpleCookie, CookieError

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
sys.path.insert(0, str(PROJECT))
from pilot.server import BoundedServer, RateBudget, Handler as LocalHandler, strict_json
from pilot.inbox import STATUSES
from dashboard.postgres_inbox import PostgresInbox

PROPERTIES = json.loads((PROJECT/"pilot"/"properties.json").read_text(encoding="utf-8"))
DEFAULT_ACCOUNTS = Path.home()/".guestpulse"/"portal"/"accounts.sqlite3"
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,39}")
INBOX_ROLES = ("editor", "viewer")
COOKIE = "gp_portal_session"
SECURE_COOKIE = "__Host-gp_portal_session"
ASSETS = {"/":("portal.html","text/html; charset=utf-8"),
          "/portal.html":("portal.html","text/html; charset=utf-8"),
          "/portal.css":("portal.css","text/css; charset=utf-8"),
          "/portal.js":("portal.js","application/javascript; charset=utf-8"),
          "/staff-install.js":("staff-install.js","application/javascript; charset=utf-8"),
          "/staff-sw.js":("staff-sw.js","application/javascript; charset=utf-8"),
          "/staff.webmanifest":("staff.webmanifest","application/manifest+json"),
          "/staff-180.png":("staff-180.png","image/png"),
          "/staff-192.png":("staff-192.png","image/png"),
          "/staff-512.png":("staff-512.png","image/png")}
SQL = """
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL TIME ZONE 'UTC';
SELECT COALESCE(json_agg(row_to_json(a)), '[]'::json)
FROM (
 SELECT (submitted_at AT TIME ZONE 'UTC')::date AS day, property_id, rating, sentiment,
        urgent_flag AS urgent, escalate_to_manager AS escalated,
        eligible_for_public_review AS eligible, COUNT(*)::int AS count
 FROM guestpulse.events
 WHERE property_id = :'property'
   AND submitted_at >= (CURRENT_DATE - INTERVAL '89 days')
   AND submitted_at < (CURRENT_DATE + INTERVAL '1 day')
 GROUP BY 1,2,3,4,5,6,7 ORDER BY 1,2,3,4,5,6,7
) a;
ROLLBACK;
"""
ROW_FIELDS = {"day","property_id","rating","sentiment","urgent","escalated","eligible","count"}

def password_hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=32768, r=8, p=1, maxmem=64*1024*1024, dklen=32)


def staff_tls_context(cert, key):
    if cert is None and key is None:
        return None
    if cert is None or key is None:
        raise ValueError("Provide both a TLS certificate and private key")
    key = Path(key).expanduser().resolve()
    if key.is_relative_to(PROJECT) or (os.name == "posix" and key.stat().st_mode & 0o077):
        raise ValueError("Use a private TLS key outside the repository")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(Path(cert).expanduser(), key)
    return context

class Accounts:
    def __init__(self, path, create=False):
        self.path = Path(path).expanduser().resolve()
        # Prevent committing even password hashes by mistake.
        if self.path.is_relative_to(PROJECT):
            raise ValueError("Account database must be outside the repository")
        if create:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            if os.name == "posix" and self.path.parent.stat().st_mode & 0o077:
                raise ValueError("Account directory must be private (mode 0700)")
            if not self.path.exists():
                fd = os.open(self.path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
                os.close(fd)
        if not self.path.is_file():
            raise ValueError("Create an account first")
        if os.name == "posix" and self.path.stat().st_mode & 0o077:
            raise ValueError("Account file must be private (mode 0600)")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if create:
                db.execute("""CREATE TABLE IF NOT EXISTS accounts(
                    username TEXT PRIMARY KEY, property_id TEXT NOT NULL,
                    salt BLOB NOT NULL, verifier BLOB NOT NULL,
                    active INTEGER NOT NULL CHECK(active IN (0,1)))""")
            db.execute("""CREATE TABLE IF NOT EXISTS additional_property_access(
                username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE,
                property_id TEXT NOT NULL,
                PRIMARY KEY (username, property_id))""")
            for table in ("accounts", "additional_property_access"):
                columns = {column[1] for column in db.execute(f"PRAGMA table_info({table})")}
                if "inbox_role" not in columns:
                    db.execute(f"""ALTER TABLE {table} ADD COLUMN inbox_role TEXT NOT NULL DEFAULT 'editor'
                        CHECK (inbox_role IN ('editor', 'viewer'))""")
            db.execute("""CREATE TABLE IF NOT EXISTS delivery_operator_access(
                username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE,
                property_id TEXT NOT NULL,
                PRIMARY KEY (username, property_id))""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def create(self, username, prop, password, role="editor"):
        if not isinstance(username,str) or not USERNAME.fullmatch(username) or prop not in PROPERTIES or not isinstance(password,str) or not 14 <= len(password) <= 128 or role not in INBOX_ROLES:
            raise ValueError("Use lowercase username (3–40 chars), known property, password 14–128 chars")
        salt = secrets.token_bytes(16)
        verifier = password_hash(password,salt)
        with closing(self.connect()) as db, db:
            db.execute("""INSERT INTO accounts (username, property_id, salt, verifier, active, inbox_role)
                VALUES (?, ?, ?, ?, 1, ?)""", (username, prop, salt, verifier, role))

    def lookup(self, username):
        with closing(self.connect()) as db:
            return db.execute("SELECT property_id,salt,verifier,active FROM accounts WHERE username=?",(username,)).fetchone()

    def verify(self, username, password):
        if not isinstance(username,str) or not USERNAME.fullmatch(username) or not isinstance(password,str) or not 1 <= len(password) <= 128:
            return False
        record=self.lookup(username)
        # Unknown accounts still exercise the same expensive hash.
        salt, expected = (record[1],record[2]) if record else (b"\x00"*16,b"\x00"*32)
        valid = hmac.compare_digest(password_hash(password,salt),expected)
        return bool(record and record[3] and valid and record[0] in PROPERTIES)

    def disable(self, username):
        with closing(self.connect()) as db, db:
            if not db.execute("UPDATE accounts SET active=0 WHERE username=?",(username,)).rowcount:
                raise ValueError("Account not found")
            db.execute("DELETE FROM delivery_operator_access WHERE username=?", (username,))

    def update_property_access(self, username, prop, grant, role=None):
        if prop not in PROPERTIES or (role is not None and (not grant or role not in INBOX_ROLES)):
            raise ValueError("Unknown property or role")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = db.execute("SELECT property_id FROM accounts WHERE username=?", (username,)).fetchone()
            if record is None:
                raise ValueError("Account not found")
            if record[0] == prop:
                raise ValueError("The account's primary property is already assigned")
            if grant:
                db.execute("""INSERT INTO additional_property_access (username, property_id, inbox_role)
                    VALUES (?, ?, COALESCE(?, 'editor')) ON CONFLICT (username, property_id)
                    DO UPDATE SET inbox_role=? WHERE ? IS NOT NULL""", (username, prop, role, role, role))
            else:
                db.execute("DELETE FROM additional_property_access WHERE username=? AND property_id=?",
                           (username, prop))
            if not grant or role == "viewer":
                db.execute("DELETE FROM delivery_operator_access WHERE username=? AND property_id=?", (username, prop))

    def set_property_role(self, username, prop, role):
        if prop not in PROPERTIES or role not in INBOX_ROLES:
            raise ValueError("Unknown property or role")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            updated = db.execute("UPDATE accounts SET inbox_role=? WHERE username=? AND property_id=?",
                                 (role, username, prop)).rowcount
            if not updated:
                updated = db.execute("""UPDATE additional_property_access SET inbox_role=?
                    WHERE username=? AND property_id=?""", (role, username, prop)).rowcount
            if not updated:
                raise ValueError("Staff member is not assigned to this property")
            if role == "viewer":
                db.execute("DELETE FROM delivery_operator_access WHERE username=? AND property_id=?", (username, prop))

    def properties_for(self, username):
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT accounts.property_id, access.property_id
                FROM accounts
                LEFT JOIN additional_property_access AS access USING (username)
                WHERE accounts.username=? AND accounts.active=1
                ORDER BY access.property_id""", (username,)).fetchall()
        if not rows or rows[0][0] not in PROPERTIES:
            return ()
        primary = rows[0][0]
        return (primary, *(prop for _, prop in rows if prop in PROPERTIES and prop != primary))

    @staticmethod
    def active_property_staff(db, prop):
        rows = db.execute("""SELECT accounts.username, accounts.property_id,
                CASE WHEN accounts.property_id=? THEN accounts.inbox_role ELSE access.inbox_role END
            FROM accounts LEFT JOIN additional_property_access AS access
              ON access.username=accounts.username AND access.property_id=?
            WHERE accounts.active=1 AND (accounts.property_id=? OR access.username IS NOT NULL)
            ORDER BY accounts.username""", (prop, prop, prop))
        return {username: role for username, primary, role in rows if primary in PROPERTIES}

    def staff_for(self, prop):
        with closing(self.connect()) as db:
            return self.active_property_staff(db, prop)

    def set_delivery_operator(self, username, prop, enabled):
        if prop not in PROPERTIES:
            raise ValueError("Unknown property")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if enabled:
                if self.active_property_staff(db, prop).get(username) != "editor":
                    raise ValueError("Delivery operators must be active editors for this property")
                db.execute("INSERT INTO delivery_operator_access VALUES (?, ?) ON CONFLICT DO NOTHING", (username, prop))
            else:
                db.execute("DELETE FROM delivery_operator_access WHERE username=? AND property_id=?", (username, prop))

    @contextmanager
    def delivery_operator_access(self, username, prop):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            grant = db.execute("""SELECT 1 FROM delivery_operator_access
                WHERE username=? AND property_id=?""", (username, prop)).fetchone()
            yield bool(grant and self.active_property_staff(db, prop).get(username) == "editor")

    @contextmanager
    def inbox_write_staff(self, prop):
        # Keep the authorization snapshot open through the write. Readers can
        # check permissions concurrently while operators update grants separately.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            yield self.active_property_staff(db, prop)

class Sessions:
    def __init__(self, ttl=1800, capacity=128, clock=time.monotonic):
        self.ttl,self.capacity,self.clock=ttl,capacity,clock
        self.entries={}
        self.lock=threading.Lock()

    @staticmethod
    def key(token):
        return hashlib.sha256(token.encode("ascii")).digest()

    def purge(self):
        now=self.clock()
        for key in list(self.entries):
            if self.entries[key][1]<=now:
                del self.entries[key]

    def create(self,username):
        with self.lock:
            self.purge()
            if len(self.entries)>=self.capacity:
                raise OverflowError("Session capacity")
            token=secrets.token_urlsafe(32)
            self.entries[self.key(token)]=(username,self.clock()+self.ttl)
            return token

    def get(self,token):
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
            return None
        with self.lock:
            self.purge()
            entry=self.entries.get(self.key(token))
            return entry[0] if entry else None

    def revoke(self,token):
        if isinstance(token,str) and re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
            with self.lock:
                self.entries.pop(self.key(token),None)

def demo_rows(prop):
    end=dt.datetime.now(dt.timezone.utc).date()
    index=list(PROPERTIES).index(prop)
    rows=[]
    for i in range(90):
        rating=(i+index)%5+1
        rows.append(dict(day=(end-dt.timedelta(days=i)).isoformat(),property_id=prop,rating=rating,
                         sentiment="happy" if rating>=4 else "unhappy" if rating<=2 else "neutral",
                         urgent=rating==1 and i%3==0,escalated=rating<=2,eligible=i%3!=0,count=index+1))
    return rows

def live_rows(prop):
    if prop not in PROPERTIES or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",prop):
        raise ValueError("Invalid property")
    result=subprocess.run(["docker","compose","exec","-T","postgres","psql","-X","-qAt",
        "-v","ON_ERROR_STOP=1","-v","property="+prop,"-U","guestpulse_app","-d","guestpulse"],
        cwd=PROJECT,input=SQL,text=True,capture_output=True,timeout=15,check=True)
    records=json.loads(result.stdout)
    if not isinstance(records,list):
        raise ValueError("Invalid upstream response")
    return records

REPORT_PATHS = {f"/api/report.csv?days={days}":days for days in (7,30,90)}
SCOPED_ANALYTICS = re.compile(r"/api/properties/([A-Za-z0-9_-]{1,64})(/summary|/report\.csv\?days=(?:7|30|90))")
SCOPED_INBOX = re.compile(r"/api/properties/([A-Za-z0-9_-]{1,64})/inbox"
                          r"(?:/([a-f0-9]{32})(?:/(assignment|history)(?:\?before=([1-9][0-9]{0,15}))?)?)?")
MAX_REVISION = 2**53-1
SCOPED_DELIVERY = re.compile(r"/api/properties/([A-Za-z0-9_-]{1,64})/deliveries(?:/([a-f0-9]{32})/retry)?")
REPORT_MODES = ("fictional", "synthetic-live", "linked-demo")
SENTIMENTS = ("happy","neutral","unhappy")

def valid_row(row, prop, end):
    if not isinstance(row,dict) or set(row)!=ROW_FIELDS or row["property_id"]!=prop:
        return False
    try:
        day=dt.date.fromisoformat(row["day"])
    except (TypeError,ValueError):
        return False
    return (row["day"]==day.isoformat() and end-dt.timedelta(days=89)<=day<=end
            and type(row["rating"]) is int and 1<=row["rating"]<=5
            and type(row["count"]) is int and 1<=row["count"]<=2147483647
            and row["sentiment"] in SENTIMENTS
            and all(type(row[key]) is bool for key in ("urgent","escalated","eligible")))

def summary(prop, live=False):
    rows=live_rows(prop) if live else demo_rows(prop)
    # Fail closed if unexpected identities or unrelated tenant rows reach the boundary.
    end=dt.datetime.now(dt.timezone.utc).date()
    if not isinstance(rows,list) or any(not valid_row(row,prop,end) for row in rows):
        raise ValueError("Invalid scoped response")
    return {"property_id":prop,"property_name":PROPERTIES[prop]["name"],"mode":"synthetic-live" if live else "fictional",
            "as_of":end.isoformat(),"rows":rows}

def report_csv(snapshot, days):
    """Export a validated aggregate snapshot, including days with no feedback."""
    if days not in REPORT_PATHS.values():
        raise ValueError("Invalid report range")
    end=dt.date.fromisoformat(snapshot["as_of"])
    start=end-dt.timedelta(days=days-1)
    prop,mode=snapshot["property_id"],snapshot["mode"]
    if prop not in PROPERTIES or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",prop) or mode not in REPORT_MODES:
        raise ValueError("Invalid report identity")
    grouped={}
    for row in snapshot["rows"]:
        if not valid_row(row,prop,end):
            raise ValueError("Invalid report row")
        if row["day"]>=start.isoformat():
            grouped.setdefault(row["day"],[]).append(row)
    buffer=io.StringIO(newline="")
    writer=csv.writer(buffer)
    writer.writerow(["date_utc","data_mode","feedback_count","average_rating","urgent_flags",
                     "escalation_flags","review_eligible","rating_1","rating_2","rating_3",
                     "rating_4","rating_5","positive","neutral","negative"])
    for offset in range(days):
        day=(start+dt.timedelta(days=offset)).isoformat()
        rows=grouped.get(day,[])
        total=sum(r["count"] for r in rows)
        avg=f'{sum(r["rating"]*r["count"] for r in rows)/total:.2f}' if total else ""
        writer.writerow([day,mode,total,avg,
            *(sum(r["count"] for r in rows if r[key]) for key in ("urgent","escalated","eligible")),
            *(sum(r["count"] for r in rows if r["rating"]==rating) for rating in range(1,6)),
            *(sum(r["count"] for r in rows if r["sentiment"]==sentiment) for sentiment in SENTIMENTS)])
    return buffer.getvalue().encode("utf-8"),f"guestpulse-{prop}-{mode}-{start}-{end}.csv"

class PortalServer(BoundedServer):
    def __init__(self,address,accounts,live=False,**kwargs):
        self.accounts=accounts
        self.sessions=Sessions()
        self.live=live
        self.inbox=PostgresInbox() if live else None
        self.login_budget=RateBudget(12)
        super().__init__(address,PortalHandler,max_workers=4,**kwargs)

class PortalHandler(LocalHandler):
    def session_cookie_name(self):
        return SECURE_COOKIE if self.server.tls_context is not None else COOKIE

    def set_session_cookie(self, token, max_age):
        secure = "; Secure" if self.server.tls_context is not None else ""
        self.pending_cookie = (f"{self.session_cookie_name()}={token}; Path=/; HttpOnly; "
                               f"SameSite=Strict; Max-Age={max_age}{secure}")

    def data_mode(self):
        return "synthetic-live" if self.server.live else "fictional"

    def property_snapshot(self, prop):
        return summary(prop, self.server.live)

    def end_headers(self):
        cookie=getattr(self,"pending_cookie",None)
        if cookie:
            self.send_header("Set-Cookie",cookie)
            self.pending_cookie=None
        attachment=getattr(self,"pending_attachment",None)
        if attachment:
            self.send_header("Content-Disposition",f'attachment; filename="{attachment}"')
            self.pending_attachment=None
        super().end_headers()

    def token_from_cookie(self):
        values=self.headers.get_all("Cookie",[])
        if len(values)!=1 or len(values[0])>2048:
            return None
        # Reject ambiguous duplicates instead of allowing a parser to pick one.
        name = self.session_cookie_name()
        if sum(part.strip().split("=",1)[0]==name for part in values[0].split(";"))!=1:
            return None
        try:
            cookies=SimpleCookie();cookies.load(values[0])
            return cookies[name].value if name in cookies else None
        except CookieError:
            return None

    def account(self):
        token=self.token_from_cookie()
        username=self.server.sessions.get(token)
        if not username:
            return None
        properties = self.server.accounts.properties_for(username)
        if not properties:
            self.server.sessions.revoke(token)
            return None
        return username, properties

    def require_account(self):
        try:
            account=self.account()
        except (sqlite3.Error,OSError):
            self.send(503,{"error":"Account service unavailable"})
            return None
        if not account:
            self.send(401,{"error":"Sign in required"})
        return account

    def inbox_request(self, match, data=None):
        account = self.require_account()
        if not account:
            return
        username, properties = account
        prop, item_id, operation, before = match.groups()
        if prop not in properties:
            self.send(404, {"error": "Property unavailable"})
            return
        try:
            inbox = self.server.inbox
            if operation == "history":
                if before and int(before) > MAX_REVISION:
                    self.send(400, {"error": "Invalid history cursor"})
                    return
                result = inbox.history(prop, item_id, before)
                if result is None:
                    self.send(404, {"error": "Feedback unavailable"})
                else:
                    self.send(200, {"property_id": prop, "id": item_id, **result})
                return
            if data is None:
                staff = self.server.accounts.staff_for(prop)
                role = staff.get(username)
                if role is None:
                    self.send(404, {"error": "Property unavailable"})
                    return
                listing = {"property_id": prop, "rows": inbox.entries(prop), "follow_up_role": role}
                if inbox.storage_mode == "postgres":
                    listing["assignable_staff"] = [name for name, permission in staff.items()
                                                   if role == permission == "editor"]
                    with self.server.accounts.delivery_operator_access(username, prop) as operator:
                        listing["delivery_operator"] = operator
                self.send(200, listing)
                return
            result = self.write_inbox(inbox, prop, item_id, operation, data, username)
        except (sqlite3.Error, OSError, ValueError, subprocess.SubprocessError):
            self.send(503, {"error": "Feedback inbox unavailable"})
            return
        if result == "invalid":
            self.send(400, {"error": "Choose a valid status or active staff member for this property."})
        elif result == "unavailable":
            self.send(404, {"error": "Property unavailable"})
        elif result == "forbidden":
            self.send(403, {"error": "This property grants read-only inbox access."})
        elif result == "missing":
            self.send(404, {"error": "Feedback unavailable"})
        elif result == "conflict":
            self.send(409, {"error": "Feedback changed. Refresh the inbox before editing again."})
        else:
            self.send(200, {"status": "saved"})

    def write_inbox(self, inbox, prop, item_id, operation, data, username):
        with self.server.accounts.inbox_write_staff(prop) as staff:
            role = staff.get(username)
            if role is None:
                return "unavailable"
            if role != "editor":
                return "forbidden"
            revision = data.get("revision")
            if type(revision) is not int or not 0 <= revision <= MAX_REVISION:
                return "invalid"
            if operation != "assignment":
                if set(data) != {"status", "revision"} or data["status"] not in STATUSES:
                    return "invalid"
                return inbox.update_status(prop, item_id, revision, data["status"], username)
            if set(data) != {"assignee", "revision"}:
                return "invalid"
            assignee = data["assignee"]
            if assignee is not None and (not isinstance(assignee, str) or staff.get(assignee) != "editor"):
                return "invalid"
            return inbox.assign(prop, item_id, revision, assignee, username)

    def delivery_request(self, match, data=None):
        account = self.require_account()
        if not account:
            return
        username, properties = account
        prop, item_id = match.groups()
        if prop not in properties:
            self.send(404, {"error": "Property unavailable"})
            return
        try:
            with self.server.accounts.delivery_operator_access(username, prop) as operator:
                if not operator:
                    self.send(403, {"error": "Delivery operator access required"})
                    return
                if item_id is None:
                    self.send(200, {"property_id": prop, "rows": self.server.inbox.delivery_issues(prop)})
                    return
                if data:
                    self.send(400, {"error": "Invalid retry request"})
                    return
                result = self.server.inbox.retry_delivery(prop, item_id, username)
        except (sqlite3.Error, OSError, ValueError, subprocess.SubprocessError):
            self.send(503, {"error": "Complaint deliveries unavailable"})
            return
        if result == "queued":
            self.send(202, {"status": "queued"})
        elif result == "conflict":
            self.send(409, {"error": "This delivery is no longer eligible for retry."})
        else:
            self.send(404, {"error": "Delivery unavailable"})

    def do_GET(self):
        if not self.local():return
        if self.path in ASSETS:
            file,kind=ASSETS[self.path]
            self.send(200,(ROOT/file).read_bytes(),kind)
            return
        inbox = getattr(self.server, "inbox", None)
        delivery = SCOPED_DELIVERY.fullmatch(self.path) if self.server.live else None
        if delivery and delivery[2] is None:
            self.delivery_request(delivery)
            return
        inbox_route = SCOPED_INBOX.fullmatch(self.path) if inbox is not None else None
        if inbox_route and (inbox_route[2] is None or (inbox_route[3] == "history" and inbox.storage_mode == "postgres")):
            self.inbox_request(inbox_route)
            return
        scoped = SCOPED_ANALYTICS.fullmatch(self.path)
        route = "/api" + scoped[2] if scoped else self.path
        if route not in ("/api/me","/api/summary") and route not in REPORT_PATHS:
            self.send(404,{"error":"Not found"});return
        account=self.require_account()
        if not account:return
        username, properties = account
        prop = scoped[1] if scoped else properties[0]
        if prop not in properties:
            self.send(404, {"error":"Property unavailable"})
            return
        if route=="/api/me":
            identity = {"username":username,"property_id":prop,"property_name":PROPERTIES[prop]["name"],
                        "mode":self.data_mode(),"properties":[{"id":p,"name":PROPERTIES[p]["name"]} for p in properties]}
            if inbox is not None:
                identity["inbox"] = inbox.storage_mode
            self.send(200, identity)
            return
        try:
            snapshot=self.property_snapshot(prop)
            if route in REPORT_PATHS:
                body,filename=report_csv(snapshot,REPORT_PATHS[route])
                self.pending_attachment=filename
                self.send(200,body,"text/csv; charset=utf-8")
            else:
                self.send(200,snapshot)
        except (ValueError,OSError,sqlite3.Error,subprocess.SubprocessError):
            self.send(503,{"error":"Property analytics unavailable"})

    def read_body(self):
        lengths=self.headers.get_all("Content-Length",[])
        types=self.headers.get_all("Content-Type",[])
        if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,4}",lengths[0]) or len(types)!=1 or self.headers.get_content_type()!="application/json" or self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding"):
            raise ValueError("Invalid framing")
        size=int(lengths[0])
        if not 0<size<=2048:raise ValueError("Invalid size")
        raw=self.rfile.read(size)
        if len(raw)!=size:raise ValueError("Truncated body")
        return strict_json(raw)

    def do_POST(self):
        if not self.local():return
        inbox = getattr(self.server, "inbox", None)
        delivery = SCOPED_DELIVERY.fullmatch(self.path) if self.server.live else None
        if delivery and delivery[2] is None:
            delivery = None
        inbox_route = SCOPED_INBOX.fullmatch(self.path) if inbox is not None else None
        if inbox_route and (inbox_route[2] is None or inbox_route[4] is not None
                           or (inbox_route[3] is not None and (inbox_route[3] != "assignment"
                                                             or inbox.storage_mode != "postgres"))):
            inbox_route = None
        if self.path not in ("/api/login","/api/logout") and inbox_route is None and delivery is None:
            self.send(404,{"error":"Not found"});return
        scheme = "https" if self.server.tls_context is not None else "http"
        if self.headers.get_all("Origin",[])!=[scheme+"://"+self.headers["Host"]]:
            self.send(403,{"error":"Same-origin POST only"});return
        if self.path=="/api/login":
            retry=self.server.login_budget.acquire()
            if retry:
                self.send(429,{"error":"Too many attempts. Try again later."},retry_after=retry);return
        try:
            data=self.read_body()
        except (ValueError,OSError):
            self.send(400,{"error":"Invalid request"});return
        if delivery:
            self.delivery_request(delivery, data)
            return
        if inbox_route:
            self.inbox_request(inbox_route, data)
            return
        if self.path=="/api/logout":
            if data:
                self.send(400,{"error":"Invalid request"});return
            self.server.sessions.revoke(self.token_from_cookie())
            self.set_session_cookie("", 0)
            self.send(200,{"status":"signed_out"});return
        if set(data)!={"username","password"}:
            self.send(400,{"error":"Invalid request"});return
        try:
            username=data["username"]
            if not self.server.accounts.verify(username,data["password"]):
                self.send(401,{"error":"Invalid username or password"});return
            self.server.sessions.revoke(self.token_from_cookie())
            token=self.server.sessions.create(username)
        except (sqlite3.Error,OSError,ValueError,OverflowError):
            self.send(503,{"error":"Sign-in unavailable"});return
        self.set_session_cookie(token, 1800)
        self.send(200,{"status":"signed_in"})

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accounts",type=Path,default=DEFAULT_ACCOUNTS)
    commands=parser.add_subparsers(dest="command",required=True)
    create=commands.add_parser("create-account");create.add_argument("--username",required=True);create.add_argument("--property",required=True,choices=sorted(PROPERTIES))
    create.add_argument("--role", choices=INBOX_ROLES, default="editor")
    disable=commands.add_parser("disable-account");disable.add_argument("--username",required=True)
    for action in ("grant-property", "revoke-property", "set-property-role"):
        access = commands.add_parser(action)
        access.add_argument("--username", required=True)
        access.add_argument("--property", required=True, choices=sorted(PROPERTIES))
        if action != "revoke-property":
            access.add_argument("--role", choices=INBOX_ROLES, required=action == "set-property-role")
    for action in ("grant-delivery-operator", "revoke-delivery-operator"):
        access = commands.add_parser(action)
        access.add_argument("--username", required=True)
        access.add_argument("--property", required=True, choices=sorted(PROPERTIES))
    serve=commands.add_parser("serve");serve.add_argument("--port",type=int,default=8767);serve.add_argument("--live-test",action="store_true")
    serve.add_argument("--tls-cert", type=Path)
    serve.add_argument("--tls-key", type=Path)
    args=parser.parse_args()
    try:
        accounts=Accounts(args.accounts,create=args.command=="create-account")
        if args.command=="create-account":
            password=getpass.getpass("Local account password: ")
            if password!=getpass.getpass("Repeat password: "):
                raise ValueError("Passwords differ")
            accounts.create(args.username,args.property,password,args.role)
            print("Local hotel account created")
        elif args.command=="disable-account":
            accounts.disable(args.username);print("Account disabled")
        elif args.command in ("grant-property", "revoke-property"):
            accounts.update_property_access(args.username, args.property, grant=args.command=="grant-property",
                                            role=getattr(args, "role", None))
            print("Property access updated")
        elif args.command=="set-property-role":
            accounts.set_property_role(args.username, args.property, args.role)
            print("Property inbox role updated")
        elif args.command in ("grant-delivery-operator", "revoke-delivery-operator"):
            accounts.set_delivery_operator(args.username, args.property, args.command=="grant-delivery-operator")
            print("Property delivery operator access updated")
        else:
            if not 1<=args.port<=65535:raise ValueError("Invalid port")
            tls_context = staff_tls_context(args.tls_cert, args.tls_key)
            scheme = "https" if tls_context else "http"
            with PortalServer(("127.0.0.1",args.port),accounts,args.live_test,tls_context=tls_context) as http:
                print(f"Private local portal: {scheme}://127.0.0.1:{args.port} (synthetic only)",flush=True)
                try:http.serve_forever()
                except KeyboardInterrupt:pass
    except (ValueError,OSError,sqlite3.Error):
        parser.exit(1,"Portal operation failed. Check the private account path, account name, password, port or TLS files.\n")

if __name__=="__main__":main()
