#!/usr/bin/env python3
"""Deliver synthetic PostgreSQL complaint notifications and operator alerts into local Mailpit."""
import argparse
from contextlib import closing
from email.message import EmailMessage
import http.client
import json
from pathlib import Path
import smtplib
import subprocess
import time
from urllib.parse import urlencode
import uuid


ROOT = Path(__file__).resolve().parents[1]
PROPERTIES = frozenset(json.loads((ROOT / "pilot" / "properties.json").read_text(encoding="utf-8")))
HOST = "127.0.0.1"
FROM = "guestpulse@example.invalid"
SMTP_TIMEOUT = 10
PSQL = ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-qAtw",
        "-h", "/var/run/postgresql", "-U", "guestpulse_complaint_worker", "-d", "guestpulse",
        "-v", "ON_ERROR_STOP=1"]
INCIDENT_ERRORS = {
    "smtp_unavailable": "Mailpit SMTP unavailable",
    "smtp_refused": "SMTP refused the complaint notification",
    "unconfirmed": "Mailpit could not confirm one capture",
    "worker_interrupted": "Worker interrupted before SMTP",
}


def query(statement, **variables):
    command = PSQL.copy()
    for key, value in variables.items():
        command.extend(("-v", f"{key}={value}"))
    result = subprocess.run(command, cwd=ROOT, input="SET statement_timeout='8s';\n" + statement + "\n",
                            encoding="utf-8", capture_output=True, timeout=15, check=True)
    return result.stdout.strip()


def claim():
    return json.loads(query("SELECT guestpulse.claim_complaint();") or "null")


def claim_operator_alert():
    return json.loads(query("SELECT guestpulse.claim_complaint_operator_alert();") or "null")


def is_operator_alert(job):
    return "incident_state" in job


def start_delivery(job):
    function = "start_complaint_operator_alert" if is_operator_alert(job) else "start_complaint_delivery"
    return query(f"SELECT guestpulse.{function}(:'job'::uuid, :'token'::uuid);",
                 job=job["job_id"], token=job["lease_token"]) == "t"


def finish(job, outcome):
    function = "finish_complaint_operator_alert" if is_operator_alert(job) else "finish_complaint_delivery"
    return query(f"SELECT guestpulse.{function}(:'job'::uuid, :'token'::uuid, :'outcome');",
                 job=job["job_id"], token=job["lease_token"], outcome=outcome) == "t"


def message_id(job):
    prefix = "operator-alert" if is_operator_alert(job) else "complaint"
    return f"guestpulse-{prefix}-{uuid.UUID(job['job_id'])}@example.invalid"


def make_message(job):
    prop, rating = job["property_id"], job["rating"]
    sentiment = job["sentiment"]
    if prop not in PROPERTIES or type(rating) is not int or not 1 <= rating <= 5 or sentiment not in (
        "unhappy", "neutral", "happy",
    ):
        raise ValueError("Unexpected synthetic complaint")
    reference = uuid.UUID(job["inbox_id"]).hex
    msg = EmailMessage()
    msg["From"] = FROM
    msg["To"] = f"manager+{prop}@example.invalid"
    msg["Subject"] = f"Synthetic complaint: {prop} / Rating {rating}/5"
    msg["Message-ID"] = f"<{message_id(job)}>"
    msg.set_content(f"Property: {prop}\nRating: {rating}/5\nSentiment: {sentiment}\n"
                    f"Urgent flag: {'Yes' if job['urgent'] is True else 'No'}\n"
                    f"GuestPulse inbox reference: {reference}\n")
    return msg


def make_operator_alert(job):
    prop, incident = job["property_id"], job["incident_state"]
    attempts, cycle = job["incident_attempts"], job["delivery_cycle"]
    if (prop not in PROPERTIES or incident not in ("failed", "uncertain")
            or type(attempts) is not int or not 0 <= attempts <= 5 or type(cycle) is not int or cycle not in (0, 1)):
        raise ValueError("Unexpected synthetic operator alert")
    complaint = message_id({"job_id": job["complaint_job_id"]})
    reference = uuid.UUID(job["inbox_id"]).hex
    reason = INCIDENT_ERRORS.get(job["incident_error"], "No error recorded")
    msg = EmailMessage()
    msg["From"] = FROM
    msg["To"] = f"operator+{prop}@example.invalid"
    msg["Subject"] = f"Synthetic operator alert: complaint delivery {incident} at {prop}"
    msg["Message-ID"] = f"<{message_id(job)}>"
    msg.set_content(f"Property: {prop}\nComplaint delivery: {incident}\nReason: {reason}\n"
                    f"Attempts: {attempts}\nCycle: {'manual retry' if cycle else 'initial'}\n"
                    f"Complaint Message-ID: {complaint}\nGuestPulse inbox reference: {reference}\n"
                    "Review Complaint delivery issues in the local staff portal.\n")
    return msg


def mailpit_matches(job, port):
    expected = message_id(job)
    path = "/api/v1/search?" + urlencode({"query": "message-id:" + expected})
    with closing(http.client.HTTPConnection(HOST, port, timeout=5)) as connection:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            raise OSError("Mailpit search unavailable")
        raw = response.read(262145)
    if len(raw) > 262144:
        raise ValueError("Mailpit search response too large")
    result = json.loads(raw)
    if not isinstance(result, dict) or not isinstance(result.get("messages"), list):
        raise ValueError("Invalid Mailpit search response")
    messages = result["messages"]
    if any(not isinstance(message, dict) or not isinstance(message.get("MessageID"), str) for message in messages):
        raise ValueError("Invalid Mailpit search result")
    return [message for message in messages if message["MessageID"].strip("<>") == expected]


def connect_mailpit(smtp, port):
    code, greeting = smtp.connect(HOST, port)
    if code != 220 or b"mailpit" not in greeting.lower():
        raise smtplib.SMTPConnectError(code, b"Expected local Mailpit SMTP")


def process(job, smtp_port, api_port):
    if job["state"] == "failed":
        return "failed after interrupted attempts"
    if job["state"] == "sending":
        try:
            matches = mailpit_matches(job, api_port)
            outcome = "sent" if len(matches) == 1 else "uncertain"
        except (OSError, ValueError, http.client.HTTPException):
            outcome = "recheck"
    else:
        msg = make_operator_alert(job) if is_operator_alert(job) else make_message(job)
        with closing(smtplib.SMTP(local_hostname="localhost", timeout=SMTP_TIMEOUT)) as smtp:
            try:
                connect_mailpit(smtp, smtp_port)
            except (OSError, smtplib.SMTPException):
                outcome = "smtp_unavailable"
            else:
                if not start_delivery(job):
                    return "lease lost before send"
                try:
                    smtp.send_message(msg)
                except (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError,
                        smtplib.SMTPHeloError):
                    outcome = "smtp_refused"
                except (OSError, smtplib.SMTPException):
                    outcome = "recheck"
                else:
                    outcome = "sent"
    return outcome if finish(job, outcome) else "lease lost after processing"


def port_number(value):
    number = int(value)
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true", required=True, help="Use the disposable local stack")
    parser.add_argument("--smtp-port", type=port_number, default=1025)
    parser.add_argument("--api-port", type=port_number, default=8025)
    parser.add_argument("--alerts-only", action="store_true", help="Process only operator alerts")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--once", action="store_true", help="Process at most one available job")
    modes.add_argument("--drain", action="store_true", help="Process available jobs, then exit")
    args = parser.parse_args()
    queues = (claim_operator_alert,) if args.alerts_only else (claim, claim_operator_alert)
    try:
        while True:
            try:
                did_work = False
                for get_job in queues:
                    job = get_job()
                    if job is None:
                        continue
                    did_work = True
                    print(process(job, args.smtp_port, args.api_port), flush=True)
                    if args.once:
                        return
                if args.once or (args.drain and not did_work):
                    return
                if not did_work:
                    time.sleep(2)
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
                if args.once or args.drain:
                    parser.exit(1, "Complaint worker could not process the local outbox.\n")
                print("Local outbox unavailable. Retrying in five seconds.", flush=True)
                time.sleep(5)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
