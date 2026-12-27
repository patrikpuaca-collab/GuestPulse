# GuestPulse Hotel Dashboard — Sprint 7 preview

A dependency-free local dashboard for hotel managers. The default mode is a fictional,
deterministic 90-day dataset across three properties. No guest names, emails, booking
identifiers, or raw feedback are displayed. The demo is not evidence of customer adoption.

## Start the demo

From the repository root, run:

```bash
python dashboard/server.py
```

Open http://127.0.0.1:8765 in a browser. Python 3.10+; no pip packages needed.
Filter by property/date, inspect counts and distributions, or download aggregated CSV.

## Connect your local GuestPulse stack

1. Configure the repository's `.env` and start the existing Docker Compose stack.
2. Run `python dashboard/server.py --live` from the repository root.
3. Open http://127.0.0.1:8765 and select **Connect local data**.

The server uses the existing `guestpulse_app` database role and a fixed, read-only SQL
transaction via `docker compose exec`. It returns aggregate counts from the last 90 UTC
calendar days. No browser-held credentials, writable endpoints, dynamic SQL, external
services, or raw guest feedback. The endpoint assumes default database/role names. It
binds to loopback only, checks Host and cross-site fetch headers, and disallows arbitrary
static file access. If the stack fails, the UI stays in demo mode with a clear message.

This is a local development preview, **not an internet-facing authenticated service**.
Anyone with local access can see aggregate data when live mode is enabled. Small
aggregates can still be identifying in context, so do not publish live output. The
dashboard shows escalation flags, not ticket status; eligibility is not delivery
confirmation. Real production access control and retention design remain future work.

## Tests

```bash
python -m unittest discover -s dashboard -p 'test_server.py'
node --check dashboard/app.js
node dashboard/test_app.cjs
```

Tests check demo assets, local/foreign Host validation, cross-site blocking, disabled
live mode, protected file paths, mocked live responses, and aggregate-only SQL. Docker
integration requires a separate run against the actual stack.

The JavaScript regression suite exercises calculations, filters, CSV scope, fallback and switching modes with a DOM stub; it is not a visual browser test.
