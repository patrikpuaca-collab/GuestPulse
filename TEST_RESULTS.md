# Test Results & Audit Status — GuestPulse v1.1 (Development)

**Audit Snapshot Date:** 2026-12-25  
**Packaging Environment:** Linux Python 3 sandbox (no Docker daemon, no PostgreSQL server, no Node.js runtime, no `curl`, no `pwsh` / Windows PowerShell).

This document strictly separates checks **actually executed** during packaging from tests that remain **unexecuted** because they require a live local environment. Nothing has been fabricated or assumed passed.

---

## A. Verified Checks Actually Executed (2026-12-25)

| Check | Scope | Command / Method | Result |
| --- | --- | --- | --- |
| **JSON syntax validation** | All 25 `.json` files (3 workflows + 22 fixtures) | `python3` `json.load()` | **PASS** — 25 valid, 0 failed |
| **Shell syntax validation (`bash -n`)** | `01-init-dbs.sh`, `import_workflows.sh`, `local_test_curl.sh` | `bash -n <file>` | **PASS** — `rc=0`, empty stderr for all 3 |
| **POSIX shell validation (`sh -n`)** | `docker/postgres/init/01-init-dbs.sh` | `sh -n <file>` | **PASS** — `rc=0`, empty stderr (safe for Alpine `/bin/sh`) |
| **Python syntax compilation** | `scripts/live_integration_test.py` | `python3` `py_compile.compile(..., doraise=True)` | **PASS** — compiled cleanly (syntax only; **not** executed against live endpoint) |
| **Line-ending audit** | All 35 source files | Binary scan for `\r\n` vs `\n` | **PASS** — All `.sh`, `.sql`, `.yml`, `.json`, `.py` are `LF`; `.ps1` files are `CRLF` |
| **Workflow graph integrity** | All 3 workflow JSONs | Python check of node names/IDs, connections, `$('...')` references | **PASS** — 0 duplicate names/IDs, 0 broken edges, 0 missing `$()` refs (`main`: 21 nodes, `error_handler`: 4 nodes, `ollama`: 5 nodes) |
| **v1.0 → v1.1 fixture parity** | `fixtures/01`–`19` | SHA-256 comparison vs `GuestPulse_n8n_Template_v1.0` | **PASS** — All 19 original fixtures are byte-for-byte identical; 3 new fixtures (`20`–`22`) present |
| **Fixture 19 vs Fixture 01 parity** | `19_concurrent_race_batch.json` | JSON deep equality check | **PASS** — Contains 10 identical payloads matching `01_happy_en.json` (1 unique idempotency key) |
| **SQL key & parameter binding check** | `Atomic Dedup Insert` & `Log Runtime Error` vs `schema_guestpulse.sql` | Regex/JSON inspection | **PASS** — Both use `queryReplacement` wrapped in `[...]`; all 18 event keys and 5 error keys match schema columns |
| **v1.1 logic verification (Python mirror)** | All 22 fixtures (21 single-event + 1 batch) | **Python re-implementation** of `Validate & Normalize Payload` rules (regexes, word boundaries, allowlist, UTF-8 SHA-256, anti-gating, redaction) | **PASS (Mirror Only — NOT Node.js/n8n execution)** — See table below |
| **v1.0 bug reproduction check** | `20_regression_false_positives.json` | Python check against v1.0 substring rules | **CONFIRMED** — v1.0 falsely matched `sue` (in `tissue`), `fire` (in `fireplace`), `stain` (in `sustainable`), and Croatian `hotel` |
| **Static secret / credential scan** | All source files + new root files | Regex scan (API keys, private keys, tokens, hardcoded passwords) | **PASS** — 0 real credentials detected; placeholders only (`REPLACE_WITH_*`) |
| **ZIP integrity & source-byte parity** | `GuestPulse_v1.1_Development.zip` | `zipfile.testzip()` + SHA-256 match of all 35 source files inside archive | **PASS** (recorded in packaging build output) |

### Python-Mirrored Fixture Verification Summary (NOT Live n8n Execution)

| Fixture | Mirrored Result | Key Flags / Errors |
| --- | --- | --- |
| `01_happy_en.json` | NEW (201) | `lang=en`, `sentiment=happy`, `urgent=False`, `review=True`, `escalate=False`, `pii_redacted=False`, `src=client` |
| `02_neutral_en.json` | NEW (201) | `lang=en`, `sentiment=neutral`, `urgent=False`, `review=True`, `escalate=False`, `pii_redacted=True` |
| `03_unhappy_en.json` | NEW (201) | `lang=en`, `sentiment=unhappy`, `urgent=True`, `review=True`, `escalate=True`, `pii_redacted=False` |
| `04_unhappy_no_review_consent_en.json` | NEW (201) | `lang=en`, `sentiment=unhappy`, `urgent=False`, `review=False`, `escalate=True`, `pii_redacted=False` |
| `05_duplicate_event_id.json` | DUP (200) | Matches `01_happy_en.json` idempotency key (`gp_evt_66dd90b2b71...`) |
| `06_derived_hash_original_no_event_id.json` | NEW (201) | `lang=en`, `sentiment=happy`, `src=derived_sha256` (`gp_auto_6a28418623...`) |
| `07_duplicate_no_event_id_normalized.json` | DUP (200) | Matches `06` normalized derived hash (`gp_auto_6a28418623...`) |
| `08_malformed_missing_fields.json` | INVALID (400) | Errors: `property_id`, `guest_email`, `rating`, `submitted_at` |
| `09_malformed_bad_types.json` | INVALID (400) | Errors: `guest_email`, `rating`, `feedback_text` length (4050 > 4000), `review_invite_consent`, `contact_consent` |
| `10_malformed_empty.json` | INVALID (400) | Error: empty JSON object |
| `11_injection_xss_sqli_formula.json` | NEW (201) | Accepted safely with formula-prefix escaping & HTML escaping (live Mailpit/Sheets check still unexecuted) |
| `12_malformed_bad_review_url.json` | INVALID (400) | Error: `review_url` (`javascript:` rejected) |
| `13_multilingual_hr_unhappy.json` | NEW (201) | `lang=hr`, `sentiment=unhappy`, `urgent=True`, `review=True`, `escalate=True` |
| `14_multilingual_de_happy.json` | NEW (201) | `lang=de`, `sentiment=happy`, `urgent=False`, `review=True`, `escalate=False` |
| `15_multilingual_it_neutral.json` | NEW (201) | `lang=it`, `sentiment=neutral`, `urgent=False`, `review=True`, `escalate=False` |
| `16_multilingual_ja_happy.json` | NEW (201) | `lang=ja`, `sentiment=happy`, `urgent=False`, `review=True`, `escalate=False` |
| `17_multilingual_es_auto_detect.json` | NEW (201) | `lang=es`, `sentiment=neutral`, `urgent=False`, `review=True`, `escalate=False` |
| `18_no_consent_all_false.json` | NEW (201) | `lang=en`, `sentiment=happy`, `review=False`, `escalate=False`, `pii_redacted=True` |
| `19_concurrent_race_batch.json` | Batch Check | 10 identical payloads, 1 unique idempotency key (concurrency race NOT executed) |
| `20_regression_false_positives.json` | NEW (201) | `lang=en`, `sentiment=happy`, `urgent=False`, `escalate=False`, `pii_redacted=True` |
| `21_regression_untrusted_review_url.json` | INVALID (400) | Error: `review_url` (`evil-phishing.example` rejected) |
| `22_regression_1star_consent_no_contact.json` | NEW (201) | `lang=en`, `sentiment=unhappy`, `urgent=False`, `review=True`, `escalate=True`, `pii_redacted=True` |

---

## B. Unexecuted Tests (NOT Run in This Environment)

The following **must** be executed on your local machine before merging to GitHub as production-ready or shipping to customers:

1. **Docker Compose validation & startup:** `docker compose config`, `docker compose up -d`, container healthchecks (`postgres:17-alpine`, `n8n`, `mailpit`).
2. **YAML syntax parsing via Compose / `yamllint`:** `PyYAML` and Docker CLI were unavailable in this sandbox (`docker-compose.yml` and `docker-compose.gpu.yml` were visually inspected only).
3. **PostgreSQL schema & init script execution:** Running `01-init-dbs.sh`, `schema_guestpulse.sql`, and `002_optional_ai_enrichment.sql` inside live PostgreSQL 17, plus verifying least-privilege `guestpulse_app` role blocks `UPDATE`/`DELETE`/`DROP` and allows `INSERT` into `events`, `errors`, and `ai_enrichment`.
4. **n8n runtime import, activation & compatibility:** Running `import_workflows.sh` / `import_workflows.ps1` and confirming all node `typeVersion`s (`webhook v2.1`, `code v2`, `if v2.2`, `googleSheets v4.7`, `respondToWebhook v1.4`, `postgres v2.6`, `emailSend v2.1`, `switch v3.2`, `httpRequest v4.2`, `errorTrigger v1`) import and execute cleanly on n8n 3.x (stable: `3.7.5`/`3.7.6` as of Dec 2026).
5. **Actual JavaScript Code-node execution in V8 / Node.js:** Notably ES2018 lookbehind regexes (`(?<![a-z0-9\u00c0-\u024f_])`), custom UTF-8 `sha256Hex()`, and `$input` / `$()` runtime expressions were **not** executed in Node.js or n8n.
6. **Live HTTP webhook test suite:** Executing `scripts/live_integration_test.py` and `scripts/local_test_curl.sh` against `http://localhost:5678/webhook/guestpulse-feedback` (auth rejection `401`/`403`, all 21 sequential fixtures, exact HTTP codes and JSON bodies).
7. **Live 10x concurrent race-condition burst:** Verifying exactly `1x201` + `9x200` HTTP responses and `COUNT(*) = 1` in `guestpulse.events`.
8. **Live Mailpit SMTP capture & escaping verification:** Confirming neutral review invites for ratings 1–5, HTML escaping of Fixture 11 XSS payloads (`<script>`, `<img onerror>`), and absence of `private.guest@example.com` in Fixture 22 manager escalation email.
9. **Live Google Sheets OAuth2 append & formula-injection check:** Confirming `'=` prefix renders as text in `Feedback_Log` and `Error_Log` with `[WITHHELD]` for both name and email when `contact_consent = false`.
10. **Fail-closed DB outage test (`HTTP 500`):** Stopping `postgres` temporarily and confirming `Respond 500 DB Error` returns `fail_closed: true, emails_sent: false` without sending emails.
11. **Global Error Handler test:** Triggering an unhandled crash in `GuestPulse Main` and confirming `guestpulse_error_handler.json` logs redacted errors and emails operator via Mailpit.
12. **PowerShell script parsing & execution:** `scripts/windows_fix_docker.ps1` and `scripts/import_workflows.ps1` were **not** parsed or executed in PowerShell (`pwsh` unavailable).
13. **Optional Ollama AI workflow & GPU passthrough:** `docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ai up -d`, `qwen3:8b` inference, timeout/fallback behavior, and zero-PII prompt inspection.

---

## C. Static Audit Findings Flagged for Independent Review (Source Files Left Unmodified)

1. **`scripts/live_integration_test.py` Python version mismatch (line 53):** Docstring states `Python 3.9+ stdlib only`, but `token: str | None` requires **Python 3.10+** (no `from __future__ import annotations`). Recommend either adding `from __future__ import annotations` or updating docstring to `Python 3.10+`.
2. **`scripts/live_integration_test.py` minor cleanup:** Unused `import os` (line 20). Line 158 interpolates `race_id` into `psql` SQL string (`race_id` is internally generated `evt_race_<unix_ts>`, so not external input, though `-v` variable binding is cleaner).
3. **`workflows/guestpulse_ollama_enrichment_optional.json` URL mismatch with Compose AI profile:** Calls `http://host.docker.internal:11434/api/chat` (bare-metal host Ollama). When using `docker compose --profile ai`, the internal DNS URL is `http://ollama:11434/api/chat`.
4. **`sql/002_optional_ai_enrichment.sql` unused by optional workflow:** `01-init-dbs.sh` creates `guestpulse.ai_enrichment` automatically, but `guestpulse_ollama_enrichment_optional.json` does not include a Postgres INSERT node yet.
5. **Unpinned Docker tags in `docker-compose.yml`:** `axllent/mailpit:latest` and default `docker.n8n.io/n8nio/n8n:${N8N_VERSION:-stable}` are floating tags. Pin exact versions (e.g., `N8N_VERSION=3.7.5` or `3.7.6` per Dec 2026 releases) in `.env` for reproducibility. (`ollama/ollama:0.40.25` is pinned and verified as a real tag released Dec 2026; `0.40.26` was released Dec 23, 2026.)
6. **Hardcoded placeholders inside workflow JSONs:** Operators must replace `REPLACE_WITH_YOUR_GOOGLE_REVIEW_LINK`, `REPLACE_WITH_YOUR_DOMAIN.example`, `REPLACE_WITH_GOOGLE_SHEET_ID`, `REPLACE_WITH_GUESTPULSE_ERROR_HANDLER_WORKFLOW_ID`, and all `REPLACE_WITH_*_CREDENTIAL_ID` values after import. (`N8N_BLOCK_ENV_ACCESS_IN_NODE=true` intentionally blocks `process.env` access inside Code nodes.)
7. **Sequential Sheet error logging before 400/500 responses:** `Log Validation Error (Sheets)` feeds `Respond 400 Invalid`, and `Log DB Error (Sheets)` feeds `Respond 500 DB Error`. Both have `onError: continueRegularOutput` so failures should not block HTTP responses, though disabling Sheets nodes during local Postgres+Mailpit tests avoids unnecessary OAuth errors/latency.
8. **Fixture re-run idempotency:** Re-running `local_test_curl.sh` or `live_integration_test.py` without clearing `guestpulse.events` causes fixed-ID fixtures to return `200 duplicate_suppressed` rather than `201 processed`.


## Independent audit — 2026-12-26

Actual Node.js execution of validator, not a live workflow:

```text
PASS validator: 01_happy_en.json
PASS validator: 02_neutral_en.json
PASS validator: 03_unhappy_en.json
PASS validator: 04_unhappy_no_review_consent_en.json
PASS validator: 05_duplicate_event_id.json
PASS validator: 06_derived_hash_original_no_event_id.json
PASS validator: 07_duplicate_no_event_id_normalized.json
PASS validator: 08_malformed_missing_fields.json
PASS validator: 09_malformed_bad_types.json
PASS validator: 10_malformed_empty.json
PASS validator: 11_injection_xss_sqli_formula.json
PASS validator: 12_malformed_bad_review_url.json
PASS validator: 13_multilingual_hr_unhappy.json
PASS validator: 14_multilingual_de_happy.json
PASS validator: 15_multilingual_it_neutral.json
PASS validator: 16_multilingual_ja_happy.json
PASS validator: 17_multilingual_es_auto_detect.json
PASS validator: 18_no_consent_all_false.json
PASS validator: 20_regression_false_positives.json
PASS validator: 21_regression_untrusted_review_url.json
PASS validator: 22_regression_1star_consent_no_contact.json
PASS structural checks: 3 workflows; 7 code nodes
PASS duplicate-key, consent, multilingual, false-positive and explicit PII checks
Not tested: live n8n, DB races, external services, free-text PII, AI inference.
```

Docker engine, n8n import, email routing and AI are unverified.
