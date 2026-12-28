# Changelog — GuestPulse v1.1 (Development)

All changes below were verified directly against `GuestPulse_n8n_Template_v1.0` (`GuestPulse_Sprint6_Source.zip`) on 2026-12-25.

## [1.1.0-dev] — 2026-12-25

### Fixed — `workflows/guestpulse_main.json`
- **Metadata:** Renamed workflow from `GuestPulse v1.0 - Feedback Ingestion & Compliance Router` to `GuestPulse v1.1 - Feedback Ingestion & Compliance Router`; bumped `versionId` from `00000000-0000-4000-8000-000000000100` to `00000000-0000-4000-8000-000000000110`; replaced `Webhook Trigger` `webhookId` placeholder with UUID `5c307dd9-525a-4cee-b06a-9fdffdb4459c`.
- **PostgreSQL `queryReplacement` array wrapping (critical fix):**
  - `Atomic Dedup Insert (Postgres)`: wrapped `JSON.stringify({...})` in `[...]` (`={{ [JSON.stringify({...})] }}`) for n8n Postgres v2.6 `$1::jsonb` parameter binding.
  - `Log Runtime Error (Postgres)`: wrapped `JSON.stringify({...})` in `[...]` for `$1::jsonb` parameter binding.
- **Keyword false-positive fix (`Validate & Normalize Payload`):**
  - Replaced substring `.includes()` matching with `matchesKeyword(lowerText, keyword)` using `escapeRegex()` and Unicode-aware boundary lookaround (`(?<![a-z0-9\u00c0-\u024f_])...(?![a-z0-9\u00c0-\u024f_])`) for non-CJK keywords (retaining `.includes()` for CJK via `hasCjk()`).
  - Prevents false positives such as `"tissue"` -> `"sue"`, `"fireplace"` -> `"fire"`, and `"sustainable"` -> `"stain"`.
- **Croatian language auto-detection fix (`detectLanguage`):**
  - Removed ambiguous English loanword `"hotel"` from the Croatian keyword regex.
  - Added unambiguous Croatian indicators: `boravak`, `kupaonica`, `doručak`, `recepcija`.
- **Review URL domain allowlist hardening (`isAllowedReviewUrl`):**
  - Restricted optional `review_url` to HTTPS URLs matching explicit `ALLOWED_REVIEW_HOSTS`: `g.page`, `google.com`, `www.google.com`, `search.google.com`, `maps.app.goo.gl`, `maps.google.com`, `tripadvisor.com`, `www.tripadvisor.com`, `booking.com`, `www.booking.com`.
  - Rejects quotes, angle brackets, backslashes, hostnames >253 chars, and single-char TLDs.
- **Email & booking normalization hardening:**
  - `guest_email`: allows RFC `+` subaddressing while rejecting leading formula chars (`=`, `-`, `@`) and consecutive dots (`..`).
  - `booking_id`: collapses internal whitespace/newlines via `.replace(/\s+/g, ' ')`.
- **Control-char & spreadsheet formula-injection hardening:**
  - `stripControls()` now also strips `\u0085`, `\u2028`, and `\u2029`.
  - `sanitizeSheetCell()` now matches leading whitespace before formula triggers (`/^\s*[=+\-@\t\r]/`).
  - Applied identical cleaning + regex email redaction (`[EMAIL_REDACTED]`) + leading-whitespace formula prefixing inside `Format DB Error` and `Build Runtime Error Record`.
- **GDPR PII minimization in Google Sheets:**
  - `sheet_guest_name` now outputs `'[WITHHELD]'` when `contact_consent !== true` (previously only `sheet_guest_email` was redacted).
- **Removed unused variable:** Removed unused `safeNameHtml` declaration in `Validate & Normalize Payload`.
- **Richer HTTP 201 webhook response (`Respond 201 Processed`):**
  - Added `urgent_flag`, `contact_consent_granted`, and `guest_pii_redacted_in_logs` (`!$json.contact_consent`) to the JSON response body.
- **Node graph & connections:** Unchanged (21 nodes; identical connection graph).

### Fixed — `workflows/guestpulse_error_handler.json`
- Renamed workflow to `GuestPulse v1.1 - Global Error Handler`; bumped `versionId` to `00000000-0000-4000-8000-000000000111`.
- `Normalize Fatal Error`: added extended control-char stripping (`\u0085`, `\u2028`, `\u2029`), email redaction (`[EMAIL_REDACTED]`), `.trim()`, and leading-whitespace formula-injection guard (`/^\s*[=+\-@\t\r]/`).

### Changed — `sql/schema_guestpulse.sql`
- Updated header comment to `GuestPulse v1.1` (PG 14+, design target PG 17).
- Added explicit database-level `CHECK` constraints on `guestpulse.events`:
  - `property_id`: `char_length(property_id) BETWEEN 1 AND 64`
  - `guest_email`: `char_length(guest_email) BETWEEN 5 AND 254`
  - `feedback_text`: `char_length(feedback_text) <= 4000`
  - `language`: `IN ('en', 'hr', 'de', 'it', 'es', 'ja')`
  - `channel`: `IN ('webhook', 'qr', 'email', 'kiosk', 'pms', 'webform')`
- Removed commented-out manual role-creation snippet (now automated via `docker/postgres/init/01-init-dbs.sh`).

### Changed — `scripts/local_test_curl.sh`
- Upgraded from basic 13-fixture loop (defaulting to `/webhook-test/...`) to full test runner (defaulting to `/webhook/...`) covering:
  - Invalid-token authentication rejection (`401`/`403`)
  - All 21 single-event fixtures (`01`–`18`, `20`–`22`) with expected HTTP status assertions
  - 10x concurrent race-condition burst using a fresh `evt_race_<timestamp>` `event_id` (expects `1x201` + `9x200`)
  - Summary pass/fail counts and non-zero exit code on failure.

### Added — Infrastructure, Optional AI, Scripts & Regression Fixtures
- `docker-compose.yml`: Local stack with `postgres:17-alpine`, `n8n:${N8N_VERSION:-stable}`, `axllent/mailpit:latest`, and optional `--profile ai` `ollama/ollama:0.40.25`. Hardened loopback-only ports, `N8N_BLOCK_ENV_ACCESS_IN_NODE=true`, `N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true`, `N8N_DIAGNOSTICS_ENABLED=false`, and GDPR execution pruning (`168h`).
- `docker-compose.gpu.yml`: Optional NVIDIA GPU reservation override for containerized Ollama.
- `docker/postgres/init/01-init-dbs.sh`: Idempotent first-boot initialization creating isolated `n8n` and `guestpulse` databases, applying core + optional SQL schemas, revoking `PUBLIC`, and granting least-privilege append-only permissions to `guestpulse_app`.
- `sql/002_optional_ai_enrichment.sql`: Additive `guestpulse.ai_enrichment` table (FK `ON DELETE CASCADE` to `guestpulse.events`, zero-PII fields, category allowlist, status check).
- `workflows/guestpulse_ollama_enrichment_optional.json`: Optional 5-node zero-PII Ollama triage & draft-reply workflow (`POST /webhook/guestpulse-ai-enrich`) with graceful JSON fallback.
- `scripts/import_workflows.sh` & `scripts/import_workflows.ps1`: CLI workflow import helpers targeting `guestpulse-n8n`.
- `scripts/windows_fix_docker.ps1`: Windows Docker Desktop / WSL 2 diagnostic and safe recovery script (optional `-RestartStack` and gated `-ResetDesktopControlDistro`).
- `scripts/live_integration_test.py`: Stdlib-only Python integration suite with strict HTTP + JSON field assertions, 10x concurrent burst, optional Mailpit PII check, and optional PostgreSQL row-count check.
- `fixtures/20_regression_false_positives.json`: Verifies English `"hotel"`, `"tissue"`, `"fireplace"`, `"sustainable"`, and `+` subaddressed email do not trigger false positives.
- `fixtures/21_regression_untrusted_review_url.json`: Verifies phishing domain (`evil-phishing.example`) is rejected (`HTTP 400`).
- `fixtures/22_regression_1star_consent_no_contact.json`: Verifies 1-star feedback with `review_invite_consent: true` and `contact_consent: false` remains eligible for public review invite while escalating privately with PII redacted.

### Added — Documentation & Package Hygiene (Packaging Step)
- `README.md`: Complete setup, Windows/Docker troubleshooting, n8n credential/placeholder mapping, testing instructions, and security checklist.
- `CHANGELOG.md`: This diff-verified changelog.
- `TEST_RESULTS.md`: Clear separation between executed static/Python-mirrored verification and unexecuted live runtime tests, plus independent audit findings.
- `.env.example`: Placeholders only for every variable referenced by `docker-compose.yml` plus `GUESTPULSE_WEBHOOK_TOKEN`.
- `.gitignore`: Excludes secrets, `.env*`, credentials, local volumes/dumps, caches, logs, and archives.

### Unchanged from v1.0
- `fixtures/01_happy_en.json` through `fixtures/19_concurrent_race_batch.json` are byte-for-byte identical (SHA-256 verified) to `GuestPulse_n8n_Template_v1.0`.

## Independent audit checkpoint (2026-12-26)
- Added executable Node.js validator regression checks; all 21 individual fixtures passed, along with duplicate-key and consent checks.
- Restored LICENSE, SECURITY.md and updated the previous structural smoke test for 22 fixtures.
- Removed destructive WSL distribution reset option, fixed Windows workflow importer to fail on nonzero Docker exits, and added a local-only startup helper.
- Updated webhook URL configuration name and documented the limitations of free-text privacy and the optional AI workflow.
- Docker, PowerShell on Windows and live integration remain untested. This is not a production release.

## CI preparation (2026-12-26)
- Added a public-repository standard-runner workflow for offline tests, Docker Compose validation, disposable stack startup, health and inactive workflow import.
- Require PostgreSQL TCP readiness to avoid treating the temporary initialization server as ready.
- Offline checks passed again. GitHub rejected branch/tree creation with HTTP 403; CI has not been published or run. Runtime integration remains unverified.
