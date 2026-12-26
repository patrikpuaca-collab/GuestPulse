-- GuestPulse v1.1 Optional Additive Migration: Local AI Enrichment (Ollama)
-- Strictly decoupled from guestpulse.events and anti-gating compliance routing.
-- Stores zero-PII tags/summaries/draft replies only when the optional Ollama workflow is run.

CREATE TABLE IF NOT EXISTS guestpulse.ai_enrichment (
    idempotency_key             TEXT PRIMARY KEY REFERENCES guestpulse.events(idempotency_key) ON DELETE CASCADE,
    model_name                  TEXT NOT NULL,
    category                    TEXT NOT NULL CHECK (category IN (
                                    'cleanliness', 'staff', 'maintenance', 'noise',
                                    'safety', 'breakfast', 'wifi', 'other'
                                )),
    summary_text                TEXT NOT NULL DEFAULT '' CHECK (char_length(summary_text) <= 500),
    draft_reply                 TEXT NOT NULL DEFAULT '' CHECK (char_length(draft_reply) <= 1200),
    ai_status                   TEXT NOT NULL CHECK (ai_status IN ('enriched', 'fallback')),
    latency_ms                  INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
