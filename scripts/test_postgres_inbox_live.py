#!/usr/bin/env python3
"""Verify the inbox on an explicitly disposable Compose stack using fictional data."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard import portal
from dashboard.postgres_inbox import FIELDS, ROLES
from pilot.demo import request, running

PRIMARY = "villa_adriatic_01"
SECONDARY = "hotel_lavanda"
PREFIX = ["docker", "compose", "exec", "-T", "postgres", "psql",
          "-X", "-qAtw", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose", "-d", "guestpulse"]


def psql(statement, *, user="postgres", check=True, **params):
    command = PREFIX + ["-U", user]
    for key, value in params.items():
        command += ["-v", f"{key}={value}"]
    return subprocess.run(command, cwd=ROOT, input=statement + "\n", encoding="utf-8",
                          capture_output=True, timeout=20, check=check)


def inbox_path(prop):
    return f"/api/properties/{prop}/inbox"


def login(port, username, passwords):
    status, _, headers = request(port, "/api/login", {"username": username, "password": passwords[username]})
    assert status == 200 and "HttpOnly" in headers["Set-Cookie"]
    return headers["Set-Cookie"].split(";", 1)[0]


def entries(port, prop, cookie):
    status, raw, headers = request(port, inbox_path(prop), cookie=cookie)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    data = json.loads(raw)
    assert data["property_id"] == prop
    assert all(set(row) == FIELDS and row["property_id"] == prop for row in data["rows"])
    assert b"@example.invalid" not in raw and b"Fictional inbox fixture" not in raw
    return {row["id"]: row for row in data["rows"]}


def seed(prop):
    event_id = "inbox-ci-" + uuid.uuid4().hex
    data = dict(property_id=prop, event_id=event_id, rating=4, feedback_text="Fictional inbox fixture",
                language="hr", guest_email=f"{event_id}@example.invalid", review_invite_consent=False,
                contact_consent=False, channel="qr")
    webhook = urllib.request.Request(
        "http://127.0.0.1:5678/webhook/guestpulse-feedback", json.dumps(data).encode(),
        {"Content-Type": "application/json", "X-GuestPulse-Token": os.environ["GUESTPULSE_WEBHOOK_TOKEN"]},
    )
    with urllib.request.urlopen(webhook, timeout=20) as response:
        assert response.status == 201
    return psql("""SELECT replace(inbox_id::text, '-', '') FROM guestpulse.events
        WHERE property_id=:'prop' AND client_event_id=:'event_id';""", prop=prop, event_id=event_id).stdout.strip()


def database_permissions(own_id, foreign_id, excluded_id):
    role = ROLES[PRIMARY]
    direct = json.loads(psql("SELECT guestpulse.inbox_entries();", user=role).stdout)
    assert own_id in {row["id"] for row in direct}
    assert all(row["property_id"] == PRIMARY for row in direct)
    for item in (foreign_id, excluded_id):
        assert psql("SELECT guestpulse.inbox_update(:'item', 0, 'resolved', 'villa_staff');",
                    user=role, item=item).stdout.strip() == "missing"
    for statement, user in (
        ("SELECT guest_email FROM guestpulse.events;", role),
        ("UPDATE guestpulse.feedback_follow_up SET status='resolved';", role),
        ("SET ROLE " + ROLES[SECONDARY] + ";", role),
        ("SELECT guestpulse.inbox_entries();", "guestpulse_app"),
    ):
        result = psql(statement, user=user, check=False)
        assert result.returncode and "42501" in result.stderr, "Database privileges did not fail closed"


def restart_postgres():
    subprocess.run(["docker", "compose", "restart", "postgres"], cwd=ROOT, check=True, timeout=45)
    for _ in range(45):
        if psql("SELECT 1;", check=False).returncode == 0:
            return
        time.sleep(1)
    raise TimeoutError("Disposable PostgreSQL did not come back after restart")


def check():
    own_id, foreign_id = seed(PRIMARY), seed(SECONDARY)
    assert len(own_id) == len(foreign_id) == 32 and own_id != foreign_id
    excluded_id = psql("""INSERT INTO guestpulse.events
        (idempotency_key, event_id_source, property_id, guest_email, rating, sentiment, submitted_at)
        VALUES (:'key', 'client', :'prop', 'fictional-inbox@example.test', 4, 'happy', now())
        RETURNING replace(inbox_id::text, '-', '');""", key=uuid.uuid4().hex, prop=PRIMARY).stdout.strip()

    # Reapplying the additive migration on an existing volume preserves IDs.
    psql((ROOT / "sql" / "003_synthetic_feedback_follow_up.sql").read_text(encoding="utf-8"))
    database_permissions(own_id, foreign_id, excluded_id)

    passwords = {name: secrets.token_urlsafe(24) for name in ("villa_staff", "lavanda_staff")}
    with tempfile.TemporaryDirectory() as temp:
        account_path = Path(temp) / "staff.sqlite3"
        accounts = portal.Accounts(account_path, create=True)
        for username, prop in zip(passwords, (PRIMARY, SECONDARY)):
            accounts.create(username, prop, passwords[username])
        item = inbox_path(PRIMARY) + "/" + own_id
        with running(portal.PortalServer(("127.0.0.1", 0), accounts, live=True)) as port:
            assert request(port, inbox_path(PRIMARY))[0] == 401
            villa = login(port, "villa_staff", passwords)
            lavanda = login(port, "lavanda_staff", passwords)
            identity = json.loads(request(port, "/api/me", cookie=villa)[1])
            assert identity["inbox"] == "postgres"
            villa_rows = entries(port, PRIMARY, villa)
            assert excluded_id not in villa_rows and own_id in villa_rows
            assert (villa_rows[own_id]["status"], villa_rows[own_id]["revision"]) == ("open", 0)
            foreign_row = entries(port, SECONDARY, lavanda)[foreign_id]
            assert foreign_row["status"] == "open"

            payload = {"status": "resolved", "revision": 0}
            assert request(port, inbox_path(SECONDARY), cookie=villa)[0] == 404
            assert request(port, inbox_path(SECONDARY) + "/" + foreign_id, payload, villa)[0] == 404
            assert request(port, inbox_path(PRIMARY) + "/" + foreign_id, payload, villa)[0] == 404
            assert request(port, item, payload, villa, origin="https://invalid.example")[0] == 403
            accounts.update_property_access("villa_staff", SECONDARY, grant=True)
            assert foreign_id in entries(port, SECONDARY, villa)
            accounts.update_property_access("villa_staff", SECONDARY, grant=False)
            assert request(port, inbox_path(SECONDARY), cookie=villa)[0] == 404

            race = threading.Barrier(2)

            def edit(state):
                race.wait(timeout=5)
                return request(port, item, {"status": state, "revision": 0}, villa)[0]

            with ThreadPoolExecutor(max_workers=2) as threads:
                assert sorted(threads.map(edit, ("in_progress", "resolved"))) == [200, 409]
            saved = entries(port, PRIMARY, villa)[own_id]
            assert saved["revision"] == 1 and saved["updated_at"] and saved["updated_by"] == "villa_staff"
            assert saved["status"] in ("in_progress", "resolved")
            assert request(port, item, {"status": saved["status"], "revision": 1}, villa)[0] == 200
            assert entries(port, PRIMARY, villa)[own_id] == saved
            assert entries(port, SECONDARY, lavanda)[foreign_id] == foreign_row

        restart_postgres()
        with running(portal.PortalServer(("127.0.0.1", 0), portal.Accounts(account_path), live=True)) as port:
            assert request(port, inbox_path(PRIMARY), cookie=villa)[0] == 401
            villa = login(port, "villa_staff", passwords)
            assert entries(port, PRIMARY, villa)[own_id] == saved
            assert request(port, item, {"status": "open", "revision": 1}, villa)[0] == 200
            reopened = entries(port, PRIMARY, villa)[own_id]
            assert (reopened["status"], reopened["revision"]) == ("open", 2)

    print("PASS PostgreSQL inbox: webhook rows, database and HTTP property isolation, concurrent edits, "
          "revocation, and persistence after restarting PostgreSQL and the staff portal.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-stack", action="store_true", required=True,
                        help="Allow synthetic fixtures and a restart of the disposable database")
    parser.parse_args()
    check()
