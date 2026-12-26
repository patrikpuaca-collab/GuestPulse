#!/usr/bin/env bash
set -euo pipefail

CONTAINER="${1:-guestpulse-n8n}"
echo "Importing GuestPulse workflows into container '${CONTAINER}'..."
docker exec -u node "${CONTAINER}" n8n import:workflow --input=/workspace/workflows/guestpulse_error_handler.json
docker exec -u node "${CONTAINER}" n8n import:workflow --input=/workspace/workflows/guestpulse_main.json
docker exec -u node "${CONTAINER}" n8n import:workflow --input=/workspace/workflows/guestpulse_ollama_enrichment_optional.json
echo "Done! Next in n8n UI (http://localhost:5678):"
echo "  1. Create Header Auth, PostgreSQL (db=guestpulse, user=guestpulse_app), and SMTP (host=mailpit, port=1025) credentials."
echo "  2. Update Google Sheet placeholder or disable Google Sheets nodes for local Postgres+Mailpit testing."
echo "  3. Set Error Workflow in Main -> Settings to GuestPulse v1.1 - Global Error Handler."
echo "  4. Activate/Publish GuestPulse Main."
