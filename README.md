# GuestPulse v1.1 (Development Package)

GuestPulse is an n8n-based hospitality guest feedback ingestion, compliance-routing, and audit-logging template backed by PostgreSQL (atomic idempotency + append-only event/error tables) and optional Mailpit local SMTP testing.

> **Status:** Development snapshot prepared for independent audit prior to merging into GitHub.
> Do **not** deploy to production until all placeholders below are replaced, live integration tests pass in your local Docker/n8n environment, and audit notes in `TEST_RESULTS.md` are reviewed.

---

## Compliance & Design Invariants

1. **Strict Anti-Gating:** Public review invite eligibility (`eligible_for_public_review`) depends **only** on payload validity and `review_invite_consent === true`. Rating, sentiment, and keywords are never used to suppress or filter public review invitations.
2. **Neutral Multilingual Review Invitations:** One neutral invitation template per supported language (`en`, `hr`, `de`, `it`, `es`, `ja`) is sent identically for ratings 1 through 5.
3. **Private Manager Escalation & GDPR Minimization:** Manager escalation runs independently for `unhappy` or `urgent_flag` feedback. Guest name and email are withheld in manager emails and Google Sheets logs unless `contact_consent === true` (`[WITHHELD]` / `[ANONYMOUS - NO CONTACT CONSENT]`). Error normalizers strip control chars and redact emails (`[EMAIL_REDACTED]`).
4. **Atomic Race-Safe Idempotency:** PostgreSQL enforces `PRIMARY KEY (idempotency_key)` using `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING idempotency_key` inside a CTE, preventing duplicate side effects under concurrent webhook retry storms.
5. **Least-Privilege Database Isolation:** Separate databases (`n8n` owned by `n8n_app`, `guestpulse` accessed by append-only `guestpulse_app` with `SELECT, INSERT` on tables and `USAGE, SELECT` on `guestpulse.errors_error_id_seq`; `PUBLIC` revoked).
6. **Optional AI Enrichment (explicit identity fields omitted):** `guestpulse_ollama_enrichment_optional.json` sends only `feedback_text` and `language` (no guest name/email) to a local Ollama endpoint, falling back gracefully without touching compliance routing.

---

## Directory Structure

```text
GuestPulse_v1.1_Development/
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
│   ├── guestpulse_main.json                      # Main webhook ingestion & anti-gating router (21 nodes)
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

From the root of `GuestPulse_v1.1_Development/`:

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

> **Important DB Initialization Note:** `docker/postgres/init/01-init-dbs.sh` runs **only on first initialization** of an empty `postgres_data` volume. If you previously created the volume with broken env vars or changed passwords, recreate it with `docker compose down -v && docker compose up -d` (warning: destroys local DB data) or apply the SQL scripts manually.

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
   - **`guestpulse_main.json` -> `Validate & Normalize Payload` Code node:** Replace `DEFAULT_REVIEW_URL`, `DEFAULT_MANAGER_EMAIL`, and `DEFAULT_FROM_EMAIL` (`REPLACE_WITH_YOUR_GOOGLE_REVIEW_LINK`, `REPLACE_WITH_YOUR_DOMAIN.example`). Note: `N8N_BLOCK_ENV_ACCESS_IN_NODE=true` is enabled in Docker Compose, so Code nodes do not read `.env`.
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

### Option A: Python Suite (Recommended — checks HTTP codes, JSON fields, race burst, Mailpit, and PostgreSQL)

```bash
python3 scripts/live_integration_test.py   --url http://localhost:5678/webhook/guestpulse-feedback   --token "$GUESTPULSE_WEBHOOK_TOKEN"   --mailpit http://localhost:8025   --check-pg
```

### Option B: Bash / curl Runner

```bash
./scripts/local_test_curl.sh   "http://localhost:5678/webhook/guestpulse-feedback"   "$GUESTPULSE_WEBHOOK_TOKEN"
```

> **Note on Re-Runs:** Fixtures `01`–`04`, `06`, `11`, `13`–`18`, `20`, and `22` use fixed `event_id`s or fixed timestamps, so re-running them against a non-empty `guestpulse.events` table will return `200 duplicate_suppressed` instead of `201 processed`. Truncate `guestpulse.events` (as Postgres superuser) or reset the local volume before re-running the sequential suite. The 10x race burst uses a fresh `evt_race_<unix_timestamp>` each run.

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
   - `Route Sentiment & Escalation` -> `Send Private Manager Escalation` (error -> `Build Runtime Error Record`)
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

The development CI workflow is configured to run offline checks and a disposable Docker stack/import smoke test. It is not a full integration test: authenticated webhooks, SQL deduplication under concurrency, Mailpit delivery, Google Sheets and Ollama require separate verification.
