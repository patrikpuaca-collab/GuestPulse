#!/usr/bin/env bash
# GuestPulse v1.0 Local Webhook Test Runner
# Usage: ./scripts/local_test_curl.sh "http://localhost:5678/webhook/guestpulse-feedback" "YOUR_HEADER_TOKEN"

set -euo pipefail
WEBHOOK_URL="${1:-http://localhost:5678/webhook-test/guestpulse-feedback}"
AUTH_TOKEN="${2:-REPLACE_WITH_YOUR_X_GUESTPULSE_TOKEN}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FIXTURES_DIR="${SCRIPT_DIR}/../fixtures"

echo "Testing GuestPulse endpoint: ${WEBHOOK_URL}"
echo "---"

for f in   01_happy_en.json   02_neutral_en.json   03_unhappy_en.json   04_unhappy_no_review_consent_en.json   05_duplicate_event_id.json   06_derived_hash_original_no_event_id.json   07_duplicate_no_event_id_normalized.json   08_malformed_missing_fields.json   11_injection_xss_sqli_formula.json   13_multilingual_hr_unhappy.json   14_multilingual_de_happy.json   16_multilingual_ja_happy.json   18_no_consent_all_false.json
do
  echo ">>> Sending ${f}"
  curl -sS -w "\nHTTP %{http_code}\n"     -X POST "${WEBHOOK_URL}"     -H "Content-Type: application/json"     -H "X-GuestPulse-Token: ${AUTH_TOKEN}"     --data-binary "@${FIXTURES_DIR}/${f}"
  echo "---"
done
