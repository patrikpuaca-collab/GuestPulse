# GuestPulse

Early-stage, self-hosted hospitality feedback automation using n8n and PostgreSQL. This is a development preview, not a production-ready release. The current workflows use deterministic JavaScript rules, not an integrated LLM.

## What is included
- Authenticated webhook ingestion, validation and multilingual sentiment routing.
- PostgreSQL-backed event deduplication and audit records.
- Google Sheets feedback/error logging and SMTP review invitations and manager alerts.
- Consent-aware, rating-independent review invitation routing.
- 19 synthetic fixtures and offline structural checks.

## Getting started
1. Set up a disposable n8n instance and PostgreSQL 14+ database. Run `sql/schema_guestpulse.sql` in the dedicated database.
2. Import both JSON files from `workflows/`. Keep them inactive until configured. Replace credential references with your own n8n credentials; configure header authentication (`X-GuestPulse-Token`), PostgreSQL, Google Sheets and SMTP. Set the error workflow reference to the imported error handler.
3. Create `Feedback_Log` and `Error_Log` sheets using the column names defined in the corresponding nodes. Replace sheet IDs, sender/manager addresses and review-link placeholders. Review all configuration placeholders before activation.
4. Use synthetic data and a sandbox SMTP server only. Run `python tests/validate_guestpulse.py` (requires Python 3, Node.js and Bash). For manual webhook checks, use `bash scripts/local_test_curl.sh URL TOKEN` against your configured test endpoint. Never commit actual tokens.

## Safety and limitations
The workflows can send real emails once configured. Keep them inactive and use a mail sink during testing. The database, Sheets and n8n execution logs may retain personal data; configure access, retention, deletion and consent controls before processing real guest information. This project does not establish GDPR compliance. No live n8n, PostgreSQL, Sheets or SMTP integration test has been completed in this packaging step. No verified adoption or download statistics are available.

## Roadmap
- Validate imports and run all fixtures against a disposable n8n/PostgreSQL stack.
- Verify concurrent deduplication, failure recovery and consent routing end to end.
- Add privacy-focused logging and retention controls, deployment documentation and CI.
- Explore optional human-reviewed AI assistance after the core is validated.

## Contributing
Issues and pull requests are welcome. Use synthetic examples only; do not submit guest data or credentials. See SECURITY.md for reporting guidance.

## License
MIT (as selected in the destination GitHub repository; retain its existing LICENSE file).
