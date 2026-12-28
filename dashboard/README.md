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

## Sprint 8 — Review assistant and monthly reports

Open **Review assistant** in the sidebar. Select a language (English, Croatian,
German, Italian, Spanish, Japanese), rating and broad topics. Free multilingual
templates are the default, not an AI model. The draft is editable; changing
anything resets approval. The copy button requires manual approval. There is
no sending, publishing, persistence, or connection to review platforms.

### Optional local AI

Start your already configured Ollama instance (or the existing optional Compose
profile) and pull a local model, then run:

```bash
python dashboard/server.py --live --ollama-model qwen3:4b
```

Select **Optional local Ollama** in the assistant. The model receives only a rating,
language code and fixed topic categories, never guest names, email, review text
or booking identifiers. The endpoint is fixed to 127.0.0.1 and does not follow
redirects or use an HTTP proxy. If the local model is disabled, unavailable or
returns invalid output, the assistant substitutes a labeled template. Actual
model quality and performance need a local Ollama test; all drafts need review.
No cloud API key or paid AI subscription is required.

### Monthly reporting and scheduling

The page defaults to the previous calendar month and fictional data. To use
stored feedback, launch with `--live` and choose **Local database**. PostgreSQL
matches fixed multilingual keywords in reviews with ratings 1–3, counts each
event at most once per topic, and returns aggregate counts (not guest text).
Mentions may overlap, miss synonyms or misclassify context: they are **not**
verified complaints. Matches for Wi-Fi and food are particularly broad.
Urgent and escalation numbers are stored flags, not open tickets or deliveries.
Current-month results can be incomplete. The displayed overall average is
approximate, because the per-property averages have been rounded.

For a monthly scheduled job, run this from the repository root on the first day
of each month, with an appropriate local/private output destination:

```bash
python dashboard/report.py > monthly-report.txt
```

The previous UTC calendar month is automatically selected. To test without
Docker or choose a specific month: `python dashboard/report.py --demo --month 2026-11`.
Add `--json` for machine-readable output. No automatic email or OS scheduler is
installed by this preview; configure your own scheduler and private output path.
The local-only access and small-aggregate caveats above still apply.


## Sprint 11 — private hotel portal

See [PORTAL.md](PORTAL.md) for the local staff-account preview, sign-in,
server-enforced property scope, and verification. It is separate from the
existing unauthenticated development dashboard. Do not run that dashboard's
live mode alongside the private portal on shared systems.
