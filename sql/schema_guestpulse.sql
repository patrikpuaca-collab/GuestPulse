-- GuestPulse v1.1 PostgreSQL Schema (PostgreSQL 14+, tested design target PG 17)
-- Purpose: Atomic, race-safe idempotency, persistent audit log, and error tracking.
-- Run ONCE in a dedicated application database (do NOT mix with n8n's internal DB).

CREATE SCHEMA IF NOT EXISTS guestpulse;

CREATE TABLE IF NOT EXISTS guestpulse.events (
    idempotency_key             TEXT PRIMARY KEY,
    event_id_source             TEXT NOT NULL CHECK (event_id_source IN ('client', 'derived_sha256')),
    client_event_id             TEXT,
    property_id                 TEXT NOT NULL CHECK (char_length(property_id) BETWEEN 1 AND 64),
    booking_id                  TEXT,
    guest_name                  TEXT,
    guest_email                 TEXT NOT NULL CHECK (char_length(guest_email) BETWEEN 5 AND 254),
    rating                      SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    feedback_text               TEXT NOT NULL DEFAULT '' CHECK (char_length(feedback_text) <= 4000),
    sentiment                   TEXT NOT NULL CHECK (sentiment IN ('happy', 'neutral', 'unhappy')),
    urgent_flag                 BOOLEAN NOT NULL DEFAULT FALSE,
    language                    TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hr', 'de', 'it', 'es', 'ja')),
    channel                     TEXT NOT NULL DEFAULT 'webhook' CHECK (channel IN ('webhook', 'qr', 'email', 'kiosk', 'pms', 'webform')),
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
