#!/usr/bin/env python3
"""Verify durable complaint routing on an explicitly disposable Mailpit stack."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
import smtplib
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
import secrets
import urllib.request
import uuid

import complaint_worker as worker
sys.path.insert(0, str(worker.ROOT))
from dashboard import portal
from pilot.demo import request, running


PROPERTY = "hotel_lavanda"
SMTP_PORT = 1025
API_PORT = 8025
PSQL = ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-qAtw",
        "-U", "postgres", "-d", "guestpulse", "-v", "ON_ERROR_STOP=1"]


def sql(statement, **variables):
    command = PSQL.copy()
    for key, value in variables.items():
        command.extend(("-v", f"{key}={value}"))
    return subprocess.check_output(command, cwd=worker.ROOT, input=statement + "\n",
                                   encoding="utf-8", timeout=15).strip()


def run_worker(*args, mode="--once"):
    subprocess.run([sys.executable, str(worker.ROOT / "scripts" / "complaint_worker.py"),
                    "--synthetic", mode, *map(str, args)], check=True, timeout=60)


def submit(event):
    request = urllib.request.Request(
        "http://127.0.0.1:5678/webhook/guestpulse-feedback",
        json.dumps(event).encode(), {"Content-Type": "application/json",
            "X-GuestPulse-Token": os.environ["GUESTPULSE_WEBHOOK_TOKEN"]},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.status


def enqueue(prop=PROPERTY):
    event = dict(property_id=prop, event_id="complaint-ci-" + uuid.uuid4().hex,
                 rating=1, feedback_text="Fictional complaint marker, keep out of mail",
                 guest_email="complaint-test@example.invalid", language="en",
                 review_invite_consent=False, contact_consent=False, channel="qr")
    assert submit(event) == 201
    job = sql("""SELECT o.job_id FROM guestpulse.complaint_outbox o
        JOIN guestpulse.events e ON e.idempotency_key=o.event_key WHERE e.client_event_id=:'event';""",
        event=event["event_id"])
    return event, str(uuid.UUID(job))


def state(job):
    return json.loads(sql("""SELECT jsonb_build_object('state', state, 'attempts', attempts,
        'due', available_at <= clock_timestamp(), 'last_error', last_error, 'sent', sent_at IS NOT NULL)
        FROM guestpulse.complaint_outbox WHERE job_id=:'job'::uuid;""", job=job))


def expire(job):
    sql("""UPDATE guestpulse.complaint_outbox SET lease_until=clock_timestamp()-interval '1 second'
        WHERE job_id=:'job'::uuid;""", job=job)


def capture(job):
    return worker.mailpit_matches({"job_id": job}, API_PORT)


def operator_check(exhausted, ambiguous):
    foreign_prop = "marina_boutique"
    _, foreign = enqueue(foreign_prop)
    sql("UPDATE guestpulse.complaint_outbox SET attempts=4 WHERE job_id=:'job'::uuid;", job=foreign)
    with closing(socket.socket()) as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        run_worker("--smtp-port", unavailable.getsockname()[1])
    assert state(foreign)["state"] == "failed"

    _, interrupted = enqueue()
    sql("UPDATE guestpulse.complaint_outbox SET attempts=4 WHERE job_id=:'job'::uuid;", job=interrupted)
    assert worker.claim()["job_id"] == interrupted
    expire(interrupted)
    run_worker()
    assert state(interrupted)["last_error"] == "worker_interrupted"
    root = f"/api/properties/{PROPERTY}/deliveries"
    other = f"/api/properties/{foreign_prop}/deliveries"

    def path(job):
        return root + "/" + uuid.UUID(job).hex + "/retry"

    assert sql("""SELECT has_function_privilege('guestpulse_complaint_worker',
        'guestpulse.retry_confirmed_complaint(uuid,text)', 'EXECUTE');""") == "f"
    assert sql("""SELECT has_function_privilege('guestpulse_inbox_hotel_lavanda',
        'guestpulse.complaint_delivery_issues()', 'EXECUTE');""") == "f"
    assert sql("""SET SESSION AUTHORIZATION guestpulse_delivery_hotel_lavanda;
        SELECT guestpulse.retry_confirmed_complaint(:'job'::uuid, 'operator_staff');""", job=foreign) == "missing"

    with tempfile.TemporaryDirectory() as temp:
        accounts = portal.Accounts(Path(temp)/"operator.sqlite3", create=True)
        password = secrets.token_urlsafe(24)
        accounts.create("operator_staff", PROPERTY, password)
        accounts.create("ordinary_editor", PROPERTY, password)
        with running(portal.PortalServer(("127.0.0.1", 0), accounts, live=True)) as port:
            def login(username):
                result, _, headers = request(port, "/api/login", {"username": username, "password": password})
                assert result == 200
                return headers["Set-Cookie"].split(";", 1)[0]

            assert request(port, root)[0] == 401
            operator = login("operator_staff")
            editor = login("ordinary_editor")
            assert request(port, root, cookie=operator)[0] == 403
            accounts.set_delivery_operator("operator_staff", PROPERTY, enabled=True)
            status, details, headers = request(port, root, cookie=operator)
            assert status == 200 and headers["Cache-Control"] == "no-store"
            body = json.loads(details)
            assert body["property_id"] == PROPERTY
            assert b"@example.invalid" not in details and b"Fictional complaint marker" not in details
            displayed = {row["id"]: row for row in body["rows"]}
            assert uuid.UUID(foreign).hex not in displayed
            assert displayed[uuid.UUID(exhausted).hex]["retryable"] is True
            assert displayed[uuid.UUID(ambiguous).hex]["retryable"] is False
            assert displayed[uuid.UUID(interrupted).hex]["retryable"] is False
            assert request(port, path(exhausted), {}, editor)[0] == 403
            assert request(port, other, cookie=operator)[0] == 404
            assert request(port, path(foreign), {}, operator)[0] == 404
            assert request(port, path(exhausted), {}, operator, origin="https://invalid.example")[0] == 403
            assert request(port, path(ambiguous), {}, operator)[0] == 409
            assert request(port, path(interrupted), {}, operator)[0] == 409
            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(lambda _: request(port, path(exhausted), {}, operator)[0], range(2)))
            assert sorted(statuses) == [202, 409]
            assert state(exhausted)["state"] == "pending" and state(exhausted)["attempts"] == 0
            assert sql("""SELECT manual_retries || ':' || last_retried_by || ':' ||
                (last_retried_at IS NOT NULL)::text FROM guestpulse.complaint_outbox
                WHERE job_id=:'job'::uuid;""", job=exhausted) == "1:operator_staff:true"
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(lambda _: run_worker(), range(2)))
            assert len(capture(exhausted)) == 1 and state(exhausted)["state"] == "sent"
            assert not capture(ambiguous) and not capture(foreign)
            assert request(port, path(exhausted), {}, operator)[0] == 409
            accounts.update_property_access("operator_staff", foreign_prop, grant=True, role="editor")
            assert request(port, other, cookie=operator)[0] == 403
            accounts.set_delivery_operator("operator_staff", foreign_prop, enabled=True)
            foreign_retry = other + "/" + uuid.UUID(foreign).hex + "/retry"
            assert request(port, foreign_retry, {}, operator)[0] == 202
            sql("UPDATE guestpulse.complaint_outbox SET attempts=4 WHERE job_id=:'job'::uuid;", job=foreign)
            with closing(socket.socket()) as unavailable:
                unavailable.bind(("127.0.0.1", 0))
                run_worker("--smtp-port", unavailable.getsockname()[1])
            assert state(foreign)["state"] == "failed"
            status, details, _ = request(port, other, cookie=operator)
            assert status == 200 and json.loads(details)["rows"][0]["retryable"] is False
            assert request(port, foreign_retry, {}, operator)[0] == 409 and not capture(foreign)
            accounts.set_property_role("operator_staff", PROPERTY, "viewer")
            assert request(port, root, cookie=operator)[0] == 403
            accounts.set_property_role("operator_staff", PROPERTY, "editor")
            assert request(port, root, cookie=operator)[0] == 403
    print("PASS complaint operator: explicit property grant, scoped issue list, safe concurrent requeue, "
          "uncertain/interrupted holds, retry audit, single Mailpit capture and active-session revocation.")
    return foreign


def operator_alerts(complaint):
    return json.loads(sql("""SELECT COALESCE(jsonb_agg(to_jsonb(filtered) ORDER BY delivery_cycle), '[]'::jsonb)
        FROM (SELECT job_id, delivery_cycle, incident_state, state, attempts, last_error,
            available_at <= clock_timestamp() AS due FROM guestpulse.complaint_operator_alerts
            WHERE complaint_job_id=:'job'::uuid) AS filtered;""", job=complaint))


def capture_alert(alert):
    return worker.mailpit_matches(alert, API_PORT)


def exhaust_complaint(smtp_port):
    _, complaint = enqueue()
    sql("UPDATE guestpulse.complaint_outbox SET attempts=4 WHERE job_id=:'job'::uuid;", job=complaint)
    run_worker("--smtp-port", smtp_port)
    assert state(complaint)["state"] == "failed"
    return complaint


def verify_operator_alerts(confirmed, ambiguous, manual_failure):
    run_worker("--alerts-only", mode="--drain")
    cases = ((confirmed, ("failed",)), (ambiguous, ("uncertain",)), (manual_failure, ("failed", "failed")))
    for complaint, expected in cases:
        rows = operator_alerts(complaint)
        assert [row["incident_state"] for row in rows] == list(expected)
        assert [row["delivery_cycle"] for row in rows] == list(range(len(expected)))
        for row in rows:
            assert row["state"] == "sent"
            captures = capture_alert(row)
            assert len(captures) == 1
            prop = "marina_boutique" if complaint == manual_failure else PROPERTY
            assert captures[0]["To"][0]["Address"] == f"operator+{prop}@example.invalid"
            url = f"http://127.0.0.1:{API_PORT}/api/v1/message/{captures[0]['ID']}"
            with urllib.request.urlopen(url, timeout=5) as response:
                body = json.load(response)["Text"]
            assert f"Complaint delivery: {row['incident_state']}" in body
            assert worker.message_id({"job_id": complaint}) in body
            assert "complaint-test@example.invalid" not in body and "Fictional complaint marker" not in body
    assert not capture(ambiguous)

    # The same failed broker cannot send the alert either. Its own queue survives
    # the outage and competing workers can produce just one capture after recovery.
    with closing(socket.socket()) as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        bad_port = unavailable.getsockname()[1]
        retry = exhaust_complaint(bad_port)
        before = operator_alerts(retry)
        assert len(before) == 1 and before[0]["state"] == "pending" and before[0]["attempts"] == 0
        run_worker("--alerts-only", "--smtp-port", bad_port)
        alert = operator_alerts(retry)[0]
        assert alert["state"] == "pending" and alert["attempts"] == 1 and not alert["due"]
        assert alert["last_error"] == "smtp_unavailable" and not capture_alert(alert)
    sql("""UPDATE guestpulse.complaint_operator_alerts SET available_at=clock_timestamp()
        WHERE complaint_job_id=:'job'::uuid;""", job=retry)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: run_worker("--alerts-only"), range(2)))
    result = operator_alerts(retry)
    assert len(result) == 1 and result[0]["state"] == "sent" and result[0]["attempts"] == 2
    assert len(capture_alert(result[0])) == 1

    # Recover an accepted alert whose worker never marked it sent.
    _, stale = enqueue()
    claim = worker.claim()
    assert claim["job_id"] == stale and worker.start_delivery(claim)
    expire(stale)
    run_worker()
    row = operator_alerts(stale)[0]
    alert = worker.claim_operator_alert()
    assert alert["job_id"] == row["job_id"] and worker.start_delivery(alert)
    with closing(smtplib.SMTP(local_hostname="localhost", timeout=10)) as smtp:
        worker.connect_mailpit(smtp, SMTP_PORT)
        smtp.send_message(worker.make_operator_alert(alert))
    sql("""UPDATE guestpulse.complaint_operator_alerts SET lease_until=clock_timestamp()-interval '1 second'
        WHERE complaint_job_id=:'job'::uuid;""", job=stale)
    run_worker("--alerts-only")
    row = operator_alerts(stale)[0]
    assert row["state"] == "sent" and row["attempts"] == 1 and len(capture_alert(row)) == 1

    # Migration replay and repeated drains do not recreate or resend alerts.
    snapshot = operator_alerts(stale)
    migration = (worker.ROOT / "sql" / "007_synthetic_complaint_operator_alerts.sql").read_text(encoding="utf-8")
    sql(migration)
    run_worker("--alerts-only", mode="--drain")
    assert operator_alerts(stale) == snapshot and len(capture_alert(row)) == 1
    assert sql("""SELECT has_function_privilege('guestpulse_app',
        'guestpulse.claim_complaint_operator_alert()', 'EXECUTE');""") == "f"
    print("PASS automatic complaint alerts: both terminal states, one alert per delivery cycle, "
          "outage retry, concurrent worker deduplication, accepted mail recovery and migration replay.")


def check():
    key = uuid.uuid4().hex
    insert = """INSERT INTO guestpulse.events
        (idempotency_key, event_id_source, property_id, guest_email, rating, sentiment, escalate_to_manager, submitted_at)
        VALUES (:'key', 'client', 'hotel_lavanda', :'email', 1, 'unhappy', true, now());"""
    simulated = "fixture@example.invalid"
    sql("BEGIN;\n" + insert + "\nROLLBACK;", key=key, email=simulated)
    assert sql("SELECT count(*) FROM guestpulse.complaint_outbox WHERE event_key=:'key';", key=key) == "0"
    sql(insert, key=key, email="fixture@example.test")
    assert sql("SELECT count(*) FROM guestpulse.complaint_outbox WHERE event_key=:'key';", key=key) == "0"
    assert sql("SELECT has_table_privilege('guestpulse_app','guestpulse.complaint_outbox','UPDATE');") == "f"
    assert sql("SELECT has_table_privilege('guestpulse_complaint_worker','guestpulse.events','SELECT');") == "f"

    event, job = enqueue()
    assert submit(event) == 200
    assert state(job)["attempts"] == 0 and not capture(job)
    # Bind without listening so the failure is a definite connection failure.
    with closing(socket.socket()) as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        bad_port = unavailable.getsockname()[1]
        run_worker("--smtp-port", bad_port)
        assert state(job) == dict(state="pending", attempts=1, due=False, last_error="smtp_unavailable", sent=False)
        run_worker("--smtp-port", bad_port)
        assert state(job)["attempts"] == 1
        assert not capture(job)
    sql("UPDATE guestpulse.complaint_outbox SET available_at=clock_timestamp() WHERE job_id=:'job'::uuid;", job=job)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(run_worker) for _ in range(2)]
        for result in attempts:
            result.result()
    assert state(job)["state"] == "sent" and state(job)["attempts"] == 2
    captured = capture(job)
    assert len(captured) == 1
    assert captured[0]["To"][0]["Address"] == f"manager+{PROPERTY}@example.invalid"
    assert submit(event) == 200
    run_worker()
    assert len(capture(job)) == 1

    # A worker died before SMTP ever started. Its claim can be safely reclaimed.
    _, abandoned = enqueue()
    old_claim = worker.claim()
    assert old_claim["job_id"] == abandoned and old_claim["state"] == "claimed"
    expire(abandoned)
    run_worker()
    assert not worker.start_delivery(old_claim)
    assert state(abandoned)["state"] == "sent" and len(capture(abandoned)) == 1

    # A worker died after Mailpit accepted DATA but before acknowledging PostgreSQL.
    _, recovered = enqueue()
    claimed = worker.claim()
    assert claimed["job_id"] == recovered and worker.start_delivery(claimed)
    with closing(smtplib.SMTP(local_hostname="localhost", timeout=10)) as smtp:
        worker.connect_mailpit(smtp, SMTP_PORT)
        smtp.send_message(worker.make_message(claimed))
    expire(recovered)
    run_worker()
    assert state(recovered)["state"] == "sent" and state(recovered)["attempts"] == 1
    assert len(capture(recovered)) == 1

    # No proof of acceptance and no proof of rejection. The worker must not resend.
    _, ambiguous = enqueue()
    claimed = worker.claim()
    assert claimed["job_id"] == ambiguous and worker.start_delivery(claimed)
    expire(ambiguous)
    run_worker()
    assert state(ambiguous)["state"] == "uncertain" and not capture(ambiguous)
    run_worker()
    assert not capture(ambiguous)

    _, exhausted = enqueue()
    sql("UPDATE guestpulse.complaint_outbox SET attempts=4 WHERE job_id=:'job'::uuid;", job=exhausted)
    with closing(socket.socket()) as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        run_worker("--smtp-port", unavailable.getsockname()[1])
    assert state(exhausted)["state"] == "failed" and state(exhausted)["attempts"] == 5
    run_worker()
    assert not capture(exhausted)

    manual_failure = operator_check(exhausted, ambiguous)
    verify_operator_alerts(exhausted, ambiguous, manual_failure)
    print("PASS complaint outbox: atomic enqueue, synthetic routing, failed delivery backoff, "
          "concurrent claims, duplicate webhook suppression, abandoned lease recovery, "
          "Mailpit reconciliation, uncertain hold and retry limit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-stack", action="store_true", required=True,
                        help="Allow synthetic webhook and mail fixtures in the disposable stack")
    parser.parse_args()
    check()
