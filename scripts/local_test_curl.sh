#!/usr/bin/env bash
# GuestPulse v1.1 Complete Local Webhook Test Runner (ALL 22 fixtures + auth rejection)
# Usage:
#   ./scripts/local_test_curl.sh "http://localhost:5678/webhook/guestpulse-feedback" "YOUR_HEADER_TOKEN"
# Note: Production webhook URL (/webhook/...) requires workflow to be Published/Active.

set -euo pipefail
WEBHOOK_URL="${1:-http://localhost:5678/webhook/guestpulse-feedback}"
AUTH_TOKEN="${2:-REPLACE_WITH_YOUR_X_GUESTPULSE_TOKEN}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FIXTURES_DIR="${SCRIPT_DIR}/../fixtures"
PASS=0
FAIL=0

send_and_check() {
  local label="$1"
  local file="$2"
  local expected_code="$3"
  local token="$4"
  local resp http_code body
  resp="$(curl -sS -w "\n%{http_code}" \
    -X POST "${WEBHOOK_URL}" \
    -H "Content-Type: application/json" \
    -H "X-GuestPulse-Token: ${token}" \
    --data-binary "@${file}")"
  http_code="$(echo "${resp}" | tail -n1)"
  body="$(echo "${resp}" | sed '$d')"
  if [[ "${http_code}" == "${expected_code}" ]]; then
    echo "[PASS] ${label} -> HTTP ${http_code} | ${body}"
    PASS=$((PASS + 1))
  else
    echo "[FAIL] ${label} -> expected HTTP ${expected_code}, got ${http_code} | ${body}"
    FAIL=$((FAIL + 1))
  fi
}

echo "Testing GuestPulse endpoint: ${WEBHOOK_URL}"
echo "--- Auth Rejection Check ---"
BAD_AUTH_CODE="$(curl -sS -o /dev/null -w "%{http_code}" -X POST "${WEBHOOK_URL}" \
  -H "Content-Type: application/json" -H "X-GuestPulse-Token: invalid-token-xyz" \
  --data-binary "@${FIXTURES_DIR}/01_happy_en.json")"
if [[ "${BAD_AUTH_CODE}" == "401" || "${BAD_AUTH_CODE}" == "403" ]]; then
  echo "[PASS] invalid_token -> HTTP ${BAD_AUTH_CODE}"
  PASS=$((PASS + 1))
else
  echo "[FAIL] invalid_token -> expected 401/403, got ${BAD_AUTH_CODE}"
  FAIL=$((FAIL + 1))
fi

echo "--- Sequential Fixture Suite (21 single-event fixtures) ---"
send_and_check "01_happy_en.json"                          "${FIXTURES_DIR}/01_happy_en.json"                          201 "${AUTH_TOKEN}"
send_and_check "02_neutral_en.json"                        "${FIXTURES_DIR}/02_neutral_en.json"                        201 "${AUTH_TOKEN}"
send_and_check "03_unhappy_en.json"                        "${FIXTURES_DIR}/03_unhappy_en.json"                        201 "${AUTH_TOKEN}"
send_and_check "04_unhappy_no_review_consent_en.json"      "${FIXTURES_DIR}/04_unhappy_no_review_consent_en.json"      201 "${AUTH_TOKEN}"
send_and_check "05_duplicate_event_id.json"                "${FIXTURES_DIR}/05_duplicate_event_id.json"                200 "${AUTH_TOKEN}"
send_and_check "06_derived_hash_original_no_event_id.json" "${FIXTURES_DIR}/06_derived_hash_original_no_event_id.json" 201 "${AUTH_TOKEN}"
send_and_check "07_duplicate_no_event_id_normalized.json"  "${FIXTURES_DIR}/07_duplicate_no_event_id_normalized.json"  200 "${AUTH_TOKEN}"
send_and_check "08_malformed_missing_fields.json"          "${FIXTURES_DIR}/08_malformed_missing_fields.json"          400 "${AUTH_TOKEN}"
send_and_check "09_malformed_bad_types.json"               "${FIXTURES_DIR}/09_malformed_bad_types.json"               400 "${AUTH_TOKEN}"
send_and_check "10_malformed_empty.json"                   "${FIXTURES_DIR}/10_malformed_empty.json"                   400 "${AUTH_TOKEN}"
send_and_check "11_injection_xss_sqli_formula.json"        "${FIXTURES_DIR}/11_injection_xss_sqli_formula.json"        201 "${AUTH_TOKEN}"
send_and_check "12_malformed_bad_review_url.json"          "${FIXTURES_DIR}/12_malformed_bad_review_url.json"          400 "${AUTH_TOKEN}"
send_and_check "13_multilingual_hr_unhappy.json"           "${FIXTURES_DIR}/13_multilingual_hr_unhappy.json"           201 "${AUTH_TOKEN}"
send_and_check "14_multilingual_de_happy.json"             "${FIXTURES_DIR}/14_multilingual_de_happy.json"             201 "${AUTH_TOKEN}"
send_and_check "15_multilingual_it_neutral.json"           "${FIXTURES_DIR}/15_multilingual_it_neutral.json"           201 "${AUTH_TOKEN}"
send_and_check "16_multilingual_ja_happy.json"             "${FIXTURES_DIR}/16_multilingual_ja_happy.json"             201 "${AUTH_TOKEN}"
send_and_check "17_multilingual_es_auto_detect.json"       "${FIXTURES_DIR}/17_multilingual_es_auto_detect.json"       201 "${AUTH_TOKEN}"
send_and_check "18_no_consent_all_false.json"              "${FIXTURES_DIR}/18_no_consent_all_false.json"              201 "${AUTH_TOKEN}"
send_and_check "20_regression_false_positives.json"        "${FIXTURES_DIR}/20_regression_false_positives.json"        201 "${AUTH_TOKEN}"
send_and_check "21_regression_untrusted_review_url.json"   "${FIXTURES_DIR}/21_regression_untrusted_review_url.json"   400 "${AUTH_TOKEN}"
send_and_check "22_regression_1star_consent_no_contact.json" "${FIXTURES_DIR}/22_regression_1star_consent_no_contact.json" 201 "${AUTH_TOKEN}"

echo "--- Concurrent Race Burst (10 simultaneous requests with unique event_id) ---"
RACE_TMP="$(mktemp -d)"
trap 'rm -rf "${RACE_TMP}"' EXIT
RACE_ID="evt_race_$(date +%s)"
sed "s/evt_demo_001/${RACE_ID}/g" "${FIXTURES_DIR}/01_happy_en.json" > "${RACE_TMP}/payload.json"
for i in $(seq 1 10); do
  curl -sS -o /dev/null -w "%{http_code}\n" -X POST "${WEBHOOK_URL}" \
    -H "Content-Type: application/json" -H "X-GuestPulse-Token: ${AUTH_TOKEN}" \
    --data-binary "@${RACE_TMP}/payload.json" > "${RACE_TMP}/code_${i}.txt" &
done
wait
C201="$(grep -h '^201$' "${RACE_TMP}"/code_*.txt | wc -l | tr -d ' ')"
C200="$(grep -h '^200$' "${RACE_TMP}"/code_*.txt | wc -l | tr -d ' ')"
if [[ "${C201}" == "1" && "${C200}" == "9" ]]; then
  echo "[PASS] concurrent_race_10x -> 1x201, 9x200 (event_id=${RACE_ID})"
  PASS=$((PASS + 1))
else
  echo "[FAIL] concurrent_race_10x -> expected 1x201 + 9x200, got ${C201}x201 + ${C200}x200"
  FAIL=$((FAIL + 1))
fi

echo "=== SUMMARY: PASS=${PASS} FAIL=${FAIL} ==="
[[ "${FAIL}" -eq 0 ]]
