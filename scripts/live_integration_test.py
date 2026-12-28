#!/usr/bin/env python3
"""
GuestPulse v1.1 Live Integration Test Suite (Python 3.9+ stdlib only — zero pip installs).
Tests:
  1. Unauthorized header rejection (401/403)
  2. All 21 single-event fixtures with strict HTTP code & JSON field assertions
  3. 10x concurrent race-condition burst using a fresh unique event_id (expects 1x201 + 9x200)
  4. Optional Mailpit REST API inspection (anti-gating & PII redaction in captured emails)
  5. Optional PostgreSQL verification via `docker exec guestpulse-postgres psql`
Usage:
  python scripts/live_integration_test.py \
    --url http://localhost:5678/webhook/guestpulse-feedback \
    --token "$GUESTPULSE_WEBHOOK_TOKEN" \
    --mailpit http://localhost:8025 \
    --check-pg
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

EXPECTED = [
    ("01_happy_en.json", 201, {"status": "processed", "sentiment": "happy", "language": "en", "review_invite_eligible": True, "manager_escalation_triggered": False, "rating_gated": False}),
    ("02_neutral_en.json", 201, {"status": "processed", "sentiment": "neutral", "language": "en", "review_invite_eligible": True, "manager_escalation_triggered": False, "guest_pii_redacted_in_logs": True}),
    ("03_unhappy_en.json", 201, {"status": "processed", "sentiment": "unhappy", "urgent_flag": True, "language": "en", "review_invite_eligible": True, "manager_escalation_triggered": True, "rating_gated": False}),
    ("04_unhappy_no_review_consent_en.json", 201, {"status": "processed", "sentiment": "unhappy", "review_invite_eligible": False, "manager_escalation_triggered": True}),
    ("05_duplicate_event_id.json", 200, {"status": "duplicate_suppressed", "emails_sent": False}),
    ("06_derived_hash_original_no_event_id.json", 201, {"status": "processed", "event_id_source": "derived_sha256", "sentiment": "happy"}),
    ("07_duplicate_no_event_id_normalized.json", 200, {"status": "duplicate_suppressed", "emails_sent": False}),
    ("08_malformed_missing_fields.json", 400, {"status": "rejected", "reason": "validation_failed"}),
    ("09_malformed_bad_types.json", 400, {"status": "rejected", "reason": "validation_failed"}),
    ("10_malformed_empty.json", 400, {"status": "rejected", "reason": "validation_failed"}),
    ("11_injection_xss_sqli_formula.json", 201, {"status": "processed", "sentiment": "unhappy", "review_invite_eligible": True, "manager_escalation_triggered": True}),
    ("12_malformed_bad_review_url.json", 400, {"status": "rejected", "reason": "validation_failed"}),
    ("13_multilingual_hr_unhappy.json", 201, {"status": "processed", "language": "hr", "sentiment": "unhappy", "urgent_flag": True, "review_invite_eligible": True, "manager_escalation_triggered": True}),
    ("14_multilingual_de_happy.json", 201, {"status": "processed", "language": "de", "sentiment": "happy", "review_invite_eligible": True, "manager_escalation_triggered": False}),
    ("15_multilingual_it_neutral.json", 201, {"status": "processed", "language": "it", "sentiment": "neutral", "review_invite_eligible": True}),
    ("16_multilingual_ja_happy.json", 201, {"status": "processed", "language": "ja", "sentiment": "happy", "review_invite_eligible": True}),
    ("17_multilingual_es_auto_detect.json", 201, {"status": "processed", "language": "es", "sentiment": "neutral", "review_invite_eligible": True}),
    ("18_no_consent_all_false.json", 201, {"status": "processed", "review_invite_eligible": False, "manager_escalation_triggered": False, "guest_pii_redacted_in_logs": True}),
    ("20_regression_false_positives.json", 201, {"status": "processed", "language": "en", "sentiment": "happy", "urgent_flag": False, "manager_escalation_triggered": False, "guest_pii_redacted_in_logs": True}),
    ("21_regression_untrusted_review_url.json", 400, {"status": "rejected", "reason": "validation_failed"}),
    ("22_regression_1star_consent_no_contact.json", 201, {"status": "processed", "sentiment": "unhappy", "review_invite_eligible": True, "manager_escalation_triggered": True, "guest_pii_redacted_in_logs": True, "rating_gated": False}),
]


def post_json(url: str, raw_bytes: bytes, token: str | None, timeout: int = 20):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["X-GuestPulse-Token"] = token
    req = urllib.request.Request(url, data=raw_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def check_mailpit(mailpit_url: str):
    req = urllib.request.Request(f"{mailpit_url.rstrip('/')}/api/v1/messages?limit=100")
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    msgs = data.get("messages", [])
    issues = []
    # Ensure fixture 22 manager escalation withheld Private Guest email & name
    for m in msgs:
        subj = m.get("Subject", "")
        if "Rating 1/5" in subj and "villa_adriatic_01" in subj:
            mid = m["ID"]
            with urllib.request.urlopen(f"{mailpit_url.rstrip('/')}/api/v1/message/{mid}", timeout=10) as r:
                detail = json.loads(r.read().decode("utf-8"))
            txt = detail.get("Text", "")
            if "private.guest@example.com" in txt:
                issues.append("PII LEAK: private.guest@example.com appeared in manager escalation without contact_consent!")
    return len(msgs), issues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--mailpit", default="")
    parser.add_argument("--check-pg", action="store_true")
    parser.add_argument("--pg-container", default="guestpulse-postgres")
    parser.add_argument("--pg-db", default="guestpulse")
    parser.add_argument("--pg-user", default="guestpulse_app")
    args = parser.parse_args()

    fixtures_dir = Path(__file__).resolve().parent.parent / "fixtures"
    passed = 0
    failed = 0
    report = []

    # 1. Auth rejection
    code, body = post_json(args.url, (fixtures_dir / "01_happy_en.json").read_bytes(), "bad-token-123")
    ok = code in (401, 403)
    print(f"[{'PASS' if ok else 'FAIL'}] auth_reject -> HTTP {code}")
    report.append({"test": "auth_reject", "ok": ok, "http_code": code})
    passed += int(ok); failed += int(not ok)

    # 2. Sequential fixtures
    for fname, exp_code, exp_fields in EXPECTED:
        raw = (fixtures_dir / fname).read_bytes()
        code, body = post_json(args.url, raw, args.token)
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"_raw": body[:200]}
        mismatches = {}
        if code != exp_code:
            mismatches["http_code"] = {"expected": exp_code, "got": code}
        for k, v in exp_fields.items():
            if parsed.get(k) != v:
                mismatches[k] = {"expected": v, "got": parsed.get(k)}
        ok = not mismatches
        print(f"[{'PASS' if ok else 'FAIL'}] {fname} -> HTTP {code}" + ("" if ok else f" | mismatches={mismatches}"))
        report.append({"test": fname, "ok": ok, "http_code": code, "mismatches": mismatches})
        passed += int(ok); failed += int(not ok)

    # 3. 10x concurrent race burst (unique event_id so never collides with fixture 01)
    base_payload = json.loads((fixtures_dir / "01_happy_en.json").read_text(encoding="utf-8"))
    race_id = f"evt_race_{int(time.time())}"
    base_payload["event_id"] = race_id
    race_bytes = json.dumps(base_payload).encode("utf-8")
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = [ex.submit(post_json, args.url, race_bytes, args.token) for _ in range(10)]
        codes = [f.result()[0] for f in futs]
    c201 = codes.count(201)
    c200 = codes.count(200)
    ok = (c201 == 1 and c200 == 9)
    print(f"[{'PASS' if ok else 'FAIL'}] concurrent_race_10x ({race_id}) -> {c201}x201, {c200}x200 (codes={codes})")
    report.append({"test": "concurrent_race_10x", "ok": ok, "codes": codes})
    passed += int(ok); failed += int(not ok)

    # 4. Mailpit check (optional)
    if args.mailpit:
        try:
            count, issues = check_mailpit(args.mailpit)
            ok = not issues and count >= 10
            print(f"[{'PASS' if ok else 'FAIL'}] mailpit_check -> captured={count}, issues={issues}")
            report.append({"test": "mailpit_check", "ok": ok, "captured": count, "issues": issues})
            passed += int(ok); failed += int(not ok)
        except Exception as exc:
            print(f"[FAIL] mailpit_check -> {exc}")
            failed += 1

    # 5. PostgreSQL check (optional)
    if args.check_pg:
        try:
            out = subprocess.check_output(
                ["docker", "exec", args.pg_container, "psql", "-U", args.pg_user, "-d", args.pg_db,
                 "-tAc", f"SELECT COUNT(*) FROM guestpulse.events WHERE client_event_id = '{race_id}';"],
                text=True
            ).strip()
            ok = (out == "1")
            print(f"[{'PASS' if ok else 'FAIL'}] pg_race_row_count -> count={out} (expected 1)")
            report.append({"test": "pg_race_row_count", "ok": ok, "count": out})
            passed += int(ok); failed += int(not ok)
        except Exception as exc:
            print(f"[FAIL] pg_race_row_count -> {exc}")
            failed += 1

    print(f"\n=== SUMMARY: PASS={passed} FAIL={failed} ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
