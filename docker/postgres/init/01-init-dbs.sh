#!/bin/sh
set -eu

# Creates two strictly isolated databases on first Postgres volume initialization:
#   1) ${N8N_DB_NAME}       owned by ${N8N_DB_USER}       (n8n internal state)
#   2) ${GUESTPULSE_DB_NAME} with schema `guestpulse` + least-privilege ${GUESTPULSE_APP_USER}

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "postgres" \
  -v n8n_db="$N8N_DB_NAME" \
  -v n8n_user="$N8N_DB_USER" \
  -v n8n_pass="$N8N_DB_PASSWORD" \
  -v gp_db="$GUESTPULSE_DB_NAME" \
  -v gp_user="$GUESTPULSE_APP_USER" \
  -v gp_pass="$GUESTPULSE_APP_PASSWORD" <<'EOSQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'n8n_user', :'n8n_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'n8n_user')\gexec

SELECT format('CREATE DATABASE %I OWNER %I', :'n8n_db', :'n8n_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'n8n_db')\gexec

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'gp_user', :'gp_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'gp_user')\gexec

SELECT format('CREATE DATABASE %I', :'gp_db')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'gp_db')\gexec
EOSQL

# Apply GuestPulse core schema inside the dedicated guestpulse database
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/schema_guestpulse.sql

# Apply optional AI enrichment table (safe to ignore if not using Ollama)
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/002_optional_ai_enrichment.sql

# Enforce least-privilege runtime permissions for GuestPulse n8n Postgres credential
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -v gp_db="$GUESTPULSE_DB_NAME" \
  -v gp_user="$GUESTPULSE_APP_USER" <<'EOSQL'
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'gp_db')\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'gp_db', :'gp_user')\gexec
SELECT format('GRANT USAGE ON SCHEMA guestpulse TO %I', :'gp_user')\gexec
SELECT format('GRANT SELECT, INSERT ON guestpulse.events TO %I', :'gp_user')\gexec
SELECT format('GRANT SELECT, INSERT ON guestpulse.errors TO %I', :'gp_user')\gexec
SELECT format('GRANT SELECT, INSERT ON guestpulse.ai_enrichment TO %I', :'gp_user')\gexec
SELECT format('GRANT USAGE, SELECT ON SEQUENCE guestpulse.errors_error_id_seq TO %I', :'gp_user')\gexec
EOSQL

# Add the synthetic staff inbox and its scoped runtime roles.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/003_synthetic_feedback_follow_up.sql
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/004_synthetic_inbox_assignment_history.sql
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/005_synthetic_complaint_outbox.sql
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/006_synthetic_complaint_operator.sql
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$GUESTPULSE_DB_NAME" \
  -f /opt/guestpulse-sql/007_synthetic_complaint_operator_alerts.sql

echo "GuestPulse DB initialization completed (isolated n8n + guestpulse databases)."
