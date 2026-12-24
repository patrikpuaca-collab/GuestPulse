-- GuestPulse v1.0 PostgreSQL Schema (PostgreSQL 14+)
-- Purpose: Atomic, race-safe idempotency, persistent audit log, and error tracking.
-- Run this ONCE in a dedicated application database or isolated schema
-- (do NOT mix with n8n's internal database tables).

CREATE SCHEMA IF NOT EXISTS guestpulse;

CREATE TABLE IF NOT EXISTS guestpulse.events (
    idempotency_key             TEXT PRIMARY KEY,
    event_id_source             TEXT NOT NULL CHECK (event_id_source IN ('client', 'derived_sha256')),
    client_event_id             TEXT,
    property_id                 TEXT NOT NULL,
    booking_id                  TEXT,
    guest_name                  TEXT,
    guest_email                 TEXT NOT NULL,
    rating                      SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    feedback_text               TEXT NOT NULL DEFAULT '',
    sentiment                   TEXT NOT NULL CHECK (sentiment IN ('happy', 'neutral', 'unhappy')),
    urgent_flag                 BOOLEAN NOT NULL DEFAULT FALSE,
    language                    TEXT NOT NULL DEFAULT 'en',
    channel                     TEXT NOT NULL DEFAULT 'webhook',
    review_invite_consent       BOOLEAN NOT NULL DEFAULT FALSE,
    contact_consent             BOOLEAN NOT NULL DEFAULT FALSE,
    eligible_for_public_review  BOOLEAN NOT NULL DEFAULT FALSE,
    escalate_to_manager         BOOLEAN NOT NULL DEFAULT FALSE,
    submitted_at                TIMESTAMPTZ NOT NULL,
    received_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Invariant guard: if eligible_for_public_review is true, consent must be true.
    -- Public review eligibility is intentionally independent of rating/sentiment.
    CONSTRAINT chk_review_consent CHECK (
        NOT eligible_for_public_review OR review_invite_consent = TRUE
    )
);

CREATE INDEX IF NOT EXISTS idx_guestpulse_events_property_submitted
    ON guestpulse.events (property_id, submitted_at DESC);

CREATE INDEX IF NOT EXISTS idx_guestpulse_events_escalations
    ON guestpulse.events (escalate_to_manager, received_at DESC)
    WHERE escalate_to_manager = TRUE;

CREATE TABLE IF NOT EXISTS guestpulse.errors (
    error_id                    BIGSERIAL PRIMARY KEY,
    idempotency_key             TEXT,
    property_id                 TEXT,
    workflow_name               TEXT NOT NULL DEFAULT 'GuestPulse Main',
    failed_node                 TEXT NOT NULL,
    error_stage                 TEXT NOT NULL,
    error_message               TEXT NOT NULL,
    occurred_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guestpulse_errors_occurred
    ON guestpulse.errors (occurred_at DESC);

-- Optional least-privilege runtime role example (uncomment and customize password):
-- CREATE ROLE guestpulse_app LOGIN PASSWORD 'REPLACE_WITH_STRONG_PASSWORD';
-- GRANT USAGE ON SCHEMA guestpulse TO guestpulse_app;
-- GRANT SELECT, INSERT ON guestpulse.events TO guestpulse_app;
-- GRANT SELECT, INSERT ON guestpulse.errors TO guestpulse_app;
-- GRANT USAGE, SELECT ON SEQUENCE guestpulse.errors_error_id_seq TO guestpulse_app;
