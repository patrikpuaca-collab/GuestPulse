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
import urllib.request
import uuid

import complaint_worker as worker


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


def run_worker(*args):
    subprocess.run([sys.executable, str(worker.ROOT / "scripts" / "complaint_worker.py"),
                    "--synthetic", "--once", *map(str, args)], check=True, timeout=30)


def submit(event):
    request = urllib.request.Request(
        "http://127.0.0.1:5678/webhook/guestpulse-feedback",
        json.dumps(event).encode(), {"Content-Type": "application/json",
            "X-GuestPulse-Token": os.environ["GUESTPULSE_WEBHOOK_TOKEN"]},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.status


def enqueue():
    event = dict(property_id=PROPERTY, event_id="complaint-ci-" + uuid.uuid4().hex,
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

    print("PASS complaint outbox: atomic enqueue, synthetic routing, failed delivery backoff, "
          "concurrent claims, duplicate webhook suppression, abandoned lease recovery, "
          "Mailpit reconciliation, uncertain hold and retry limit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-stack", action="store_true", required=True,
                        help="Allow synthetic webhook and mail fixtures in the disposable stack")
    parser.parse_args()
    check()
