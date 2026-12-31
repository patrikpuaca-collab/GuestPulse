# GuestPulse Sprint 9 — local QR feedback pilot

**Development only.** Fictional properties, fictional feedback, no public hosting,
no real guest emails. The standalone form demo validates requests. The connected
offline preview also records fictional ratings in a local inbox.

## Quick offline hotel demo (no Docker required)

From the repository root, with Python 3.10+ and no additional packages:

```powershell
python pilot/demo.py --check
python pilot/demo.py --property villa_adriatic_01
```

The check uses temporary loopback ports and exercises 20 rating/consent combinations,
duplicate suppression, staff authentication, property-scoped inbox, private 7/30/90-day CSV
exports and session revocation. The interactive command prompts privately for a temporary password
and starts both the guest form and staff portal in one terminal. Open the printed
product demo URL for the landing page and walkthrough, or use the printed direct
links. Sign in as `demo_staff` with that password. Choose any fictional
property listed in `properties.json`; use `--guest-port` and `--staff-port` if needed.

Submit a fictional rating on the guest form, then click Refresh in the staff
portal. The inbox shows rating, submission time, language and follow-up status for
the signed-in property's submissions. Choose **Open**, **In progress**, or
**Resolved** and select **Save status**. Use **Follow-up status** to filter the
list. Each change records the demo staff username and time. If another tab
saves first, the portal shows the latest state before you try again.

The preview stores only structured submission and follow-up fields. It discards
comments and email addresses, and counts a repeated property/event ID once.
Ratings 1–2 are flagged for follow-up. Review eligibility depends on consent
for every rating. CSV exports remain aggregate-only and use the `linked-demo`
source label.

### Keep the inbox across restarts

```powershell
python pilot/demo.py --property villa_adriatic_01 --inbox-directory ../guestpulse-demo-data
```

Use the same directory and property at the next launch, then choose a new
temporary password. The inbox keeps entries and status in `inbox.sqlite3`.
The 1,000-submission limit applies to the whole store. Start with a new private
directory for another dataset. The directory must be outside the repository.
On Unix use a directory accessible only to your account (mode 0700). On Windows
restrict the directory with OS permissions.

**No real hotel data, external API, mail service, PostgreSQL or n8n.** The
launcher removes the temporary account store and, by default, the inbox when
stopped with Ctrl+C. A forced process termination can leave
a temporary directory; delete only the matching `guestpulse-demo-*` directory
after verifying the process has stopped. On Windows, use a private OS account/temp
directory. The loopback applications are not public services. For genuine
synthetic end-to-end ingestion, use the separate disposable integration stack
described below. The standalone `pilot/server.py` dry-run mode is unchanged.

## Try the guest form on your PC

From the repository root:

```powershell
python pilot/server.py
```

Open [Villa Adriatic test form](http://127.0.0.1:8766/feedback?property=villa_adriatic_01).
Other fictional property IDs are listed in `pilot/properties.json`. The form is mobile
responsive, with fully localized English, Croatian, German, Italian, Spanish and
Japanese UI text (including validation, retry and consent messages). The supported
browser language is selected on load, with English fallback; the visitor can
change it, and that selection is submitted with the feedback. Locale selection
requires no external service or persistent storage. The localized wording is a
development draft; verify translations with native speakers before real use.
Consent is independent of rating, with both choices off
by default. A missing or unknown property link cannot submit.

## Generate printable QR test cards

Install the **optional free** ReportLab package from PyPI, then generate cards:

```powershell
python -m pip install reportlab
python pilot/qr_cards.py
```

Open `guestpulse-test-qr-cards.html` in your browser and print to PDF if needed.
Each property has its own QR and readable URL. QR generation is local; no API
or third-party QR service. The default loopback URL is accessible only on the
computer running the form. It **will not work on a guest's phone**. Do not
distribute these cards. The generator can encode a future HTTPS origin using
`--base-url`, but it does not deploy or make that origin accessible.

## Full synthetic integration (local disposable stack)

Use ONLY the n8n stack configured with Mailpit, and synthetic fixture data.
Verify the imported workflow's SMTP uses Mailpit and no real external Sheets
or email integrations are connected. Set the actual test webhook token in the
process environment (do not put it in a command history or in the browser):

```powershell
python pilot/server.py --live-test
```

This mode forwards to the fixed loopback n8n webhook. Set
`GUESTPULSE_WEBHOOK_TOKEN` securely before starting, and use `--n8n-port` if
necessary. The guest browser never receives the token. Only
`@example.invalid` email addresses are accepted, and only if a consent is
selected. Without either consent the gateway uses a stable, reserved synthetic
alias to satisfy the existing required-email database schema. This is not a
claim of anonymity for real guest text. On ambiguous failures the UI retries
the same event ID, allowing the existing n8n/SQL deduplication to suppress
duplicates. Demo mode does not retain or deduplicate events.

## Hotel onboarding checklist (before a real pilot)

- Obtain permission from a property contact; agree on a limited trial, owner,
  accessibility needs, language coverage and evaluation metrics.
- Confirm property routing, actual review URL, correct manager mailbox,
  and a dedicated SMTP sender. Configure per-property routing with authenticated
  management access; the fictional allowlist is not a multi-tenant control.
- Design real privacy notice, lawful basis, retention and deletion process,
  and optional email storage rather than synthetic aliases. Review free-text
  handling, raw execution retention, data processor agreements and consent
  wording with the property. Do not claim GDPR compliance merely from this demo.
- Deploy a separate HTTPS guest gateway, implement rate limiting, bot/spam
  controls, request size/timeouts, monitoring, abuse handling, and management
  authentication. Never expose the local n8n or dashboard ports.
- Verify mobile QR scanning and accessibility on actual devices; print only
  after the secure deployed URL and property route have been tested.
- Agree on staff responsibility for urgent feedback (not an emergency service),
  test low and high ratings with and without consent, and verify equal public
  review eligibility. No guest outreach or live data before sign-off.
- Start with a supervised, short pilot and measure submission success, duplicate
  rate, staff response time and opt-in rates. Do not promise ratings or revenue.

## Verification

```bash
python -m unittest discover -s pilot -p 'test_pilot.py'
node --check pilot/feedback.js
node pilot/test_feedback.cjs
```

The browser contract test uses a mock DOM and fetch; it also runs via the Python
suite when Node.js is installed. It exercises every language, consent state,
retry identity, duplicate-click suppression and form reset. QR matrix tests skip
if ReportLab is absent. Scanner/device verification and
visual browser testing are separate checks. The local server intentionally
binds to loopback and is not production-ready or designed for public traffic.

## Sprint 10 — local security checks

The synthetic gateway has bounded workers and a global local submission
rate limit, strict request framing, duplicate-key rejection and safe upstream
response limits. Forwarded proxy headers are deliberately rejected. Use
`python pilot/preflight.py` to validate the resolved local Compose config without
printing secrets; use `python -m unittest discover -s pilot -p 'test_*.py'` to
run all pilot/security regression tests. See [deployment readiness gates](DEPLOYMENT.md)
for blockers before any real guest use. The loopback server is not production
authentication or an Internet-facing deployment.
