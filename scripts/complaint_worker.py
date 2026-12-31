#!/usr/bin/env python3
"""Drain GuestPulse's synthetic PostgreSQL complaint outbox into local Mailpit."""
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


def query(statement, **variables):
    command = PSQL.copy()
    for key, value in variables.items():
        command.extend(("-v", f"{key}={value}"))
    result = subprocess.run(command, cwd=ROOT, input="SET statement_timeout='8s';\n" + statement + "\n",
                            encoding="utf-8", capture_output=True, timeout=15, check=True)
    return result.stdout.strip()


def claim():
    return json.loads(query("SELECT guestpulse.claim_complaint();") or "null")


def start_delivery(job):
    return query("SELECT guestpulse.start_complaint_delivery(:'job'::uuid, :'token'::uuid);",
                 job=job["job_id"], token=job["lease_token"]) == "t"


def finish(job, outcome):
    return query("SELECT guestpulse.finish_complaint_delivery(:'job'::uuid, :'token'::uuid, :'outcome');",
                 job=job["job_id"], token=job["lease_token"], outcome=outcome) == "t"


def message_id(job):
    return f"guestpulse-complaint-{uuid.UUID(job['job_id'])}@example.invalid"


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
        msg = make_message(job)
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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--once", action="store_true", help="Process at most one available job")
    modes.add_argument("--drain", action="store_true", help="Process available jobs, then exit")
    args = parser.parse_args()
    try:
        while True:
            try:
                job = claim()
                if job is not None:
                    print(process(job, args.smtp_port, args.api_port), flush=True)
                if args.once or (args.drain and job is None):
                    return
                if job is None:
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
