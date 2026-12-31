# GuestPulse — hospitality feedback and staff analytics

GuestPulse is a development-stage hospitality feedback toolkit: a multilingual guest form, n8n/PostgreSQL feedback ingestion and consent-aware routing, and local aggregate analytics for hotel staff.

**Current status: synthetic preview only.** No real hotel data, public deployment or production security/compliance certification. The development branch contains the connected offline preview and disposable integration tests. See [production readiness gates](pilot/DEPLOYMENT.md) before considering a real pilot.

## Try it in two minutes (no Docker, no paid API)

From the repository root, with Python 3.10+ and only the standard library:

```bash
python pilot/demo.py --check
python pilot/demo.py --property villa_adriatic_01
```

Choose a temporary 14–128 character password when prompted. Open the printed
**Product demo** URL for the local landing page and the two walkthrough links:

1. Submit fictional feedback using the guest form (six interface languages).
2. Sign in to the local staff portal as `demo_staff` with that password.
3. Refresh the staff portal, change a rating's follow-up status in **Feedback inbox**, and export an aggregate CSV.

The demo counts each property/event ID once. Data clears on normal exit by default.
Pass `--inbox-directory` with a private directory outside the repository to keep
ratings and follow-up status across restarts. The inbox accepts up to 1,000 fictional
submissions and discards comments and email addresses. Both servers bind to loopback.
See the [inbox walkthrough](pilot/README.md#keep-the-inbox-across-restarts).

## Development components

| Component | What it provides |
| --- | --- |
| [Guest form and QR pilot](pilot/README.md) | Six-language form, opt-in choices, safe synthetic gateway and printable test QR |
| [Local staff portal](dashboard/PORTAL.md) | Password-protected local accounts, property-scoped demo inbox, aggregates, CSV and session revocation |
| [Staff app and one-property rehearsal](pilot/STAFF_APP_PILOT.md) | Home-screen installation, local HTTPS and a synthetic pilot checklist |
| [Hotel dashboard and review assistant](dashboard/README.md) | Fictional or local synthetic analytics, monthly reports and human-reviewed multilingual drafts |
| [Production readiness](pilot/DEPLOYMENT.md) | Explicit constraints, security preflight and launch gates |
| [Development backlog](BACKLOG.md) | Audit findings, prioritized pilot work and acceptance checks |
| [Synthetic complaint worker](scripts/COMPLAINT_OUTBOX.md) | PostgreSQL outbox, Mailpit delivery, retries and automatic operator alerts |
| [Original audit and historical tests](TEST_RESULTS.md) | Packaging baseline and early regression evidence; see newer CI results below |

## Verified development evidence (29–30 December 2026)

Both [development checks](https://github.com/patrikpuaca-collab/GuestPulse/actions/runs/52839957935)
and [authenticated integration](https://github.com/patrikpuaca-collab/GuestPulse/actions/runs/52839957832)
passed at commit `d73ac22`, before the SQLite inbox change.

Both GitHub Actions runs for commit [`25b5d303`](https://github.com/patrikpuaca-collab/GuestPulse/commit/25b5d3033abb837fe118af4f091ecf81884dc26b) completed successfully:

- [Development checks](https://github.com/patrikpuaca-collab/GuestPulse/actions/runs/52613156937): offline workflow validators, shell/Python syntax, disposable Compose startup, database/endpoints and inactive workflow import.
- [Authenticated integration](https://github.com/patrikpuaca-collab/GuestPulse/actions/runs/52613156628): authenticated synthetic webhook and database tests, Mailpit delivery counts and withheld manager identity, dashboard database checks, synthetic QR gateway, two staff property scopes, and synthetic database backup/restore rehearsal.

The above checks are on a disposable synthetic stack, not a customer's hotel. They do not establish production readiness, live external Google Sheets/Ollama behavior, operational recovery objectives or a privacy certification. See the [security gates](pilot/DEPLOYMENT.md).

## Local regression commands

```bash
python pilot/demo.py --check
python -m unittest discover -s pilot -p 'test_*.py'
python -m unittest discover -s dashboard -p 'test_*.py'
node tests/validate_offline.cjs
node pilot/test_feedback.cjs
node dashboard/test_app.cjs
```

Node.js is required only for JavaScript checks. QR matrix checks may skip if optional ReportLab is unavailable. These are development tests, not a substitute for live synthetic integration, visual/mobile accessibility or security review.

---

## Compliance & Design Invariants

1. **Strict Anti-Gating:** Public review invite eligibility (`eligible_for_public_review`) depends **only** on payload validity and `review_invite_consent === true`. Rating, sentiment, and keywords are never used to suppress or filter public review invitations.
2. **Neutral Multilingual Review Invitations:** One neutral invitation template per supported language (`en`, `hr`, `de`, `it`, `es`, `ja`) is sent identically for ratings 1 through 5.
3. **Private complaint routing:** The synthetic outbox queues `unhappy` or `urgent_flag` feedback independently of review consent. Manager alerts omit guest names, email, and comments. Google Sheets logs redact guest names and email unless `contact_consent === true`. Error normalizers redact emails.
4. **Atomic Race-Safe Idempotency:** PostgreSQL enforces `PRIMARY KEY (idempotency_key)` using `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING idempotency_key` inside a CTE, preventing duplicate side effects under concurrent webhook retry storms.
5. **Least-Privilege Database Isolation:** Separate databases (`n8n` owned by `n8n_app`, `guestpulse` accessed by append-only `guestpulse_app` with `SELECT, INSERT` on tables and `USAGE, SELECT` on `guestpulse.errors_error_id_seq`; `PUBLIC` revoked).
6. **Optional AI Enrichment:** `guestpulse_ollama_enrichment_optional.json` omits explicit identity fields, but free text may still contain personal information. Use only synthetic text until privacy controls and local Ollama behavior are reviewed. The separate dashboard's optional draft assistant uses rating, language and fixed topics rather than raw comments.

---

## Directory Structure

```text
GuestPulse/ (selected backend paths; see component links above)
├── .env.example                                  # Environment variable placeholders only
├── .gitignore                                    # Excludes secrets, .env, local data, dumps, logs, zips
├── CHANGELOG.md                                  # Exact v1.0 -> v1.1 diff-verified changelog
├── README.md                                     # Setup, usage, troubleshooting & placeholder guide
├── TEST_RESULTS.md                               # Verified static checks vs unexecuted live tests + audit notes
├── docker-compose.yml                            # postgres:17-alpine, n8n, mailpit, optional ollama (--profile ai)
├── docker-compose.gpu.yml                        # Optional NVIDIA GPU override for Ollama
├── docker/
│   └── postgres/
│       └── init/
│           └── 01-init-dbs.sh                    # Creates isolated n8n & guestpulse DBs + least-privilege roles
├── sql/
│   ├── schema_guestpulse.sql                     # Core schema: guestpulse.events & guestpulse.errors + constraints
│   └── 002_optional_ai_enrichment.sql            # Additive optional table: guestpulse.ai_enrichment
├── workflows/
│   ├── guestpulse_main.json                      # Webhook ingestion and rating-independent review invites
│   ├── guestpulse_error_handler.json             # Global error trigger handler (4 nodes)
│   └── guestpulse_ollama_enrichment_optional.json# Optional local Ollama triage/draft workflow (5 nodes)
├── scripts/
│   ├── import_workflows.sh                       # Bash workflow importer into guestpulse-n8n container
│   ├── import_workflows.ps1                      # PowerShell workflow importer into guestpulse-n8n container
│   ├── windows_fix_docker.ps1                    # Windows Docker Desktop / WSL 2 diagnostic & recovery script
│   ├── local_test_curl.sh                        # Curl test runner (auth reject + 21 fixtures + 10x race burst)
│   └── live_integration_test.py                  # Python stdlib test suite (strict JSON/Mailpit/Postgres assertions)
└── fixtures/
    ├── 01_happy_en.json ... 19_concurrent_race_batch.json    # Original v1.0 fixtures (19 files, unchanged)
    ├── 20_regression_false_positives.json                    # v1.1 regression: word boundaries, 'hotel', '+' email
    ├── 21_regression_untrusted_review_url.json               # v1.1 regression: phishing domain allowlist rejection
    └── 22_regression_1star_consent_no_contact.json           # v1.1 regression: 1-star invite + PII redaction
```

---

## Prerequisites

- **Docker Engine / Docker Desktop** (on Windows, WSL 2 backend enabled; hardware virtualization enabled in BIOS).
- **Bash** (macOS/Linux/WSL/Git Bash) or **PowerShell 5.1+/7+** (Windows) for import scripts.
- **Python 3.10+** (note: `scripts/live_integration_test.py` docstring says `3.9+`, but line 53 uses `str | None` union syntax requiring 3.10+; see `TEST_RESULTS.md`).
- **curl** (only needed for `scripts/local_test_curl.sh`).
- **Optional (AI profile):** NVIDIA driver + Container Toolkit if using `docker-compose.gpu.yml`.

---

## Installation & Local Setup

### 1. Configure `.env`

From the repository root:

```bash
cp .env.example .env
```

Edit `.env` and replace every `REPLACE_WITH_*` value:
- `POSTGRES_SUPERUSER_PASSWORD`
- `N8N_DB_PASSWORD`
- `GUESTPULSE_APP_PASSWORD`
- `N8N_ENCRYPTION_KEY` (generate via `openssl rand -hex 32` or PowerShell RNG; keep it backed up safely)
- `GUESTPULSE_WEBHOOK_TOKEN` (choose a strong random token; configure the exact same token inside n8n Header Auth)

> **n8n Version Pinning Note:** `docker-compose.yml` defaults to `N8N_VERSION=stable`, which tracks n8n 3.x (e.g., `3.7.5` / `3.7.6` as of late December 2026). To guarantee reproducible builds across machines, pin an exact tag such as `N8N_VERSION=3.7.5` (or whichever verified 3.x tag you test against) in `.env`.

### 2. Start the Local Stack

```bash
docker compose up -d
docker compose ps
```

Services bind strictly to `127.0.0.1`:
- **n8n UI:** `http://localhost:5678`
- **Mailpit Web UI:** `http://localhost:8025` (SMTP sink on `mailpit:1025` inside Docker, `127.0.0.1:1025` on host)
- **PostgreSQL 17:** `127.0.0.1:5432` (wait until healthcheck is `healthy`)

> **Important DB Initialization Note:** `docker/postgres/init/01-init-dbs.sh` runs **only on first initialization** of an empty `postgres_data` volume. If you previously created the volume with different configuration, investigate it and use an explicitly disposable synthetic stack or a reviewed migration. Never delete existing volumes as routine troubleshooting.

### 3. Windows Docker / WSL 2 Troubleshooting

If `docker info` fails on Windows (for example, `dockerDesktopLinuxEngine` named pipe missing or stale `DOCKER_HOST`):

```powershell
# Run from project root (Run as Administrator if restarting WslService)
.\scripts\windows_fix_docker.ps1 -RestartStack
```

Do not unregister WSL distributions or delete Docker volumes as part of routine startup troubleshooting. Save work before restarting WSL.

### 4. Import Workflows into n8n

Bash:
```bash
chmod +x scripts/import_workflows.sh scripts/local_test_curl.sh
./scripts/import_workflows.sh
```

PowerShell:
```powershell
.\scripts\import_workflows.ps1
```

Optional container name override: pass the container name as the first argument (default: `guestpulse-n8n`).

### 5. Post-Import n8n UI Configuration (Required Placeholders)

Open `http://localhost:5678` and complete these items before activating/publishing:

1. **Create Credentials:**
   - **Header Auth** (`GuestPulse Webhook Header Auth`): Name = `X-GuestPulse-Token`, Value = `<your GUESTPULSE_WEBHOOK_TOKEN>`.
   - **PostgreSQL** (`GuestPulse PostgreSQL`): Host = `postgres`, Port = `5432`, Database = `guestpulse`, User = `guestpulse_app`, Password = `<your GUESTPULSE_APP_PASSWORD>`, SSL = `disable` (local Docker bridge only).
   - **SMTP** (`GuestPulse SMTP`): Host = `mailpit`, Port = `1025`, SSL/TLS = off (for safe local testing).
   - **Google Sheets OAuth2** (`GuestPulse Google Sheets OAuth2`): Attach your OAuth2 credential **or** disable the Google Sheets nodes while running local Postgres+Mailpit-only tests.
2. **Replace In-Workflow Placeholders:**
   - **`guestpulse_main.json` -> `Validate & Normalize Payload` Code node:** Replace `DEFAULT_REVIEW_URL` and `DEFAULT_FROM_EMAIL` (`REPLACE_WITH_YOUR_GOOGLE_REVIEW_LINK`, `REPLACE_WITH_YOUR_DOMAIN.example`). Note: `N8N_BLOCK_ENV_ACCESS_IN_NODE=true` is enabled in Docker Compose, so Code nodes do not read `.env`.
   - **`guestpulse_main.json` & `guestpulse_error_handler.json` -> Google Sheets nodes:** Replace `REPLACE_WITH_GOOGLE_SHEET_ID` with your Spreadsheet ID containing tabs `Feedback_Log` and `Error_Log` (or disable those nodes for local testing).
   - **`guestpulse_error_handler.json` -> `Notify Operator (SMTP)`:** Replace `feedback@REPLACE_WITH_YOUR_DOMAIN.example` and `manager@REPLACE_WITH_YOUR_DOMAIN.example`.
   - **`guestpulse_main.json` -> Settings -> Error Workflow:** Replace `REPLACE_WITH_GUESTPULSE_ERROR_HANDLER_WORKFLOW_ID` by selecting `GuestPulse v1.1 - Global Error Handler` in the UI.
   - **Webhook Trigger & Credential IDs:** Ensure every node references your newly created n8n credentials (replacing `REPLACE_WITH_*_CREDENTIAL_ID`).
3. **Publish / Activate:**
   - Publish/Activate `GuestPulse v1.1 - Feedback Ingestion & Compliance Router`. The production webhook path is:
     `http://localhost:5678/webhook/guestpulse-feedback`

---

## Running Live Integration Tests

Once the stack is healthy and `GuestPulse Main` is published/active:

Start `python scripts/complaint_worker.py --synthetic` to deliver test complaints
and operator alerts to Mailpit. See the [outbox guide](scripts/COMPLAINT_OUTBOX.md) for existing volumes.

### Option A: Python Suite (Recommended — checks HTTP codes, JSON fields, race burst, Mailpit, and PostgreSQL)

```bash
python3 scripts/live_integration_test.py   --url http://localhost:5678/webhook/guestpulse-feedback   --token "$GUESTPULSE_WEBHOOK_TOKEN"   --mailpit http://localhost:8025   --check-pg
```

### Option B: Bash / curl Runner

```bash
./scripts/local_test_curl.sh   "http://localhost:5678/webhook/guestpulse-feedback"   "$GUESTPULSE_WEBHOOK_TOKEN"
```

> **Note on Re-Runs:** Fixtures `01`–`04`, `06`, `11`, `13`–`18`, `20`, and `22` use fixed `event_id`s or fixed timestamps, so re-running them against a non-empty `guestpulse.events` table will return `200 duplicate_suppressed` instead of `201 processed`. Use a fresh, isolated disposable synthetic stack for a clean sequential suite; do not truncate existing data. The 10x race burst uses a fresh `evt_race_<unix_timestamp>` each run.

---

## Optional Local AI Profile (Ollama)

To start the containerized Ollama service alongside the stack:

```bash
# CPU only
docker compose --profile ai up -d

# NVIDIA GPU passthrough (requires WSL 2 NVIDIA driver / Container Toolkit)
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ai up -d

# Pull model into the container volume (example matching default in workflow)
docker exec guestpulse-ollama ollama pull qwen3:8b
```

**Important Networking Caveat:** `workflows/guestpulse_ollama_enrichment_optional.json` currently targets `http://host.docker.internal:11434/api/chat` (designed for bare-metal host Ollama; stop bare-metal Ollama before starting `--profile ai` to avoid port `11434` conflicts). If running Ollama inside Docker Compose via `--profile ai`, update the HTTP Request node URL to `http://ollama:11434/api/chat`. Also note that `sql/002_optional_ai_enrichment.sql` creates `guestpulse.ai_enrichment`, but the optional workflow currently returns JSON directly without inserting rows into PostgreSQL.

---

## Workflow Execution Overview (`guestpulse_main.json`)

1. `Webhook Trigger` (`POST /webhook/guestpulse-feedback`, Header Auth) -> `Validate & Normalize Payload`.
2. Invalid payload (`Is Payload Valid?` = false) -> `Log Validation Error (Sheets)` (`continueRegularOutput`) -> `Respond 400 Invalid`.
3. Valid payload -> `Atomic Dedup Insert (Postgres)` (`ON CONFLICT (idempotency_key) DO NOTHING RETURNING idempotency_key`).
   - DB error branch -> `Format DB Error` -> `Log DB Error (Sheets)` (`continueRegularOutput`) -> `Respond 500 DB Error` (`fail_closed: true`, `emails_sent: false`).
4. Duplicate (`Is New Event?` = false) -> `Respond 200 Duplicate Suppressed` (`emails_sent: false`).
5. New event -> `Prepare Event Actions` fans out to:
   - `Append Feedback Log (Sheets)` (error -> `Build Runtime Error Record`)
   - `Consent Allows Review Invite?` -> `Send Rating-Independent Review Invite` (error -> `Build Runtime Error Record`)
   - A PostgreSQL trigger queues eligible synthetic complaints during event insertion. The separate worker delivers them to Mailpit.
   - `Respond 201 Processed`
6. `Build Runtime Error Record` -> `Log Runtime Error (Postgres)` -> `Log Runtime Error (Sheets)`.

---

## Security & Git Hygiene Checklist Before Production

- Verify `.env` is ignored (`git status` / `git check-ignore .env`).
- Never commit exported n8n credentials, Google OAuth JSONs, database dumps, or real guest PII.
- Replace all `REPLACE_WITH_*` placeholders across `.env`, Code nodes, Sheets nodes, SMTP nodes, and workflow `errorWorkflow` settings.
- Put n8n behind TLS (reverse proxy) and tighten `WEBHOOK_URL` / `N8N_HOST` / `N8N_PROTOCOL` before exposing externally.

## Independent offline regression checks

Run `node tests/validate_offline.cjs` from the repository root (Node.js required; no dependencies).
This executes the validator against all 21 individual fixtures, checks duplicate-key equality and consent routing, and parses the workflow code. It does not validate the PostgreSQL race, n8n runtime, mail delivery, Google Sheets or Ollama.
Free-text feedback can contain personal details even when explicit name/email fields are withheld. Do not send real guest text to the optional AI workflow before reviewing data minimization and redaction. Its draft output needs human review. Keep all workflows inactive until credentials and a local mail sink are configured.

Development CI and the separate authenticated synthetic integration workflow exercise the scopes listed in the verified evidence section above. External Google Sheets, optional Ollama inference and production security remain outside those results.
