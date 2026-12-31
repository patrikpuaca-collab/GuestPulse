-- Durable synthetic manager notifications. Historical events are not replayed.
BEGIN;

CREATE TABLE IF NOT EXISTS guestpulse.complaint_outbox (
    event_key text PRIMARY KEY REFERENCES guestpulse.events (idempotency_key) ON DELETE CASCADE,
    job_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    state text NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'claimed', 'sending', 'sent', 'failed', 'uncertain')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    lease_token uuid,
    lease_until timestamptz,
    sent_at timestamptz,
    last_error text CHECK (last_error IN ('smtp_unavailable', 'smtp_refused', 'unconfirmed', 'worker_interrupted')),
    CHECK ((state IN ('claimed', 'sending') AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
           OR (state NOT IN ('claimed', 'sending') AND lease_token IS NULL AND lease_until IS NULL)),
    CHECK ((state = 'sent') = (sent_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS complaint_outbox_pending
    ON guestpulse.complaint_outbox (available_at, job_id) WHERE state = 'pending';
CREATE INDEX IF NOT EXISTS complaint_outbox_leases
    ON guestpulse.complaint_outbox (lease_until, job_id) WHERE state IN ('claimed', 'sending');

DO $roles$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'guestpulse_complaint_executor') THEN
        CREATE ROLE guestpulse_complaint_executor NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'guestpulse_complaint_worker') THEN
        CREATE ROLE guestpulse_complaint_worker LOGIN PASSWORD NULL;
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO guestpulse_complaint_worker', current_database());
END;
$roles$;

REVOKE ALL ON guestpulse.complaint_outbox FROM PUBLIC;
GRANT USAGE ON SCHEMA guestpulse TO guestpulse_complaint_executor, guestpulse_complaint_worker;
GRANT SELECT, INSERT, UPDATE ON guestpulse.complaint_outbox TO guestpulse_complaint_executor;
GRANT SELECT (idempotency_key, property_id, inbox_id, rating, sentiment, urgent_flag)
    ON guestpulse.events TO guestpulse_complaint_executor;

CREATE OR REPLACE FUNCTION guestpulse.enqueue_synthetic_complaint()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.escalate_to_manager
       AND NEW.property_id IN ('villa_adriatic_01', 'hotel_lavanda', 'marina_boutique')
       AND lower(NEW.guest_email) ~ '@example\.(invalid|com|net|org)$' THEN
        INSERT INTO guestpulse.complaint_outbox (event_key) VALUES (NEW.idempotency_key);
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER enqueue_synthetic_complaint
    AFTER INSERT ON guestpulse.events FOR EACH ROW
    EXECUTE FUNCTION guestpulse.enqueue_synthetic_complaint();

CREATE OR REPLACE FUNCTION guestpulse.claim_complaint()
RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH candidate AS (
        SELECT job_id, state, attempts >= 5 AND state <> 'sending' AS exhausted
        FROM guestpulse.complaint_outbox
        WHERE (state = 'pending' AND available_at <= clock_timestamp())
           OR (state IN ('claimed', 'sending') AND lease_until <= clock_timestamp())
        ORDER BY COALESCE(lease_until, available_at), job_id
        LIMIT 1 FOR UPDATE SKIP LOCKED
    ), taken AS (
        UPDATE guestpulse.complaint_outbox AS o
        SET state = CASE WHEN c.exhausted THEN 'failed' WHEN c.state = 'sending' THEN 'sending' ELSE 'claimed' END,
            attempts = CASE WHEN c.exhausted OR c.state = 'sending' THEN o.attempts ELSE o.attempts + 1 END,
            lease_token = CASE WHEN c.exhausted THEN NULL ELSE gen_random_uuid() END,
            lease_until = CASE WHEN c.exhausted THEN NULL ELSE clock_timestamp() + interval '90 seconds' END,
            last_error = CASE WHEN c.exhausted THEN 'worker_interrupted' ELSE o.last_error END
        FROM candidate AS c WHERE o.job_id = c.job_id
        RETURNING o.job_id, o.event_key, o.state, o.lease_token
    )
    SELECT to_jsonb(work) FROM (
        SELECT taken.job_id, taken.state, taken.lease_token, e.property_id, e.inbox_id,
               e.rating, e.sentiment, e.urgent_flag AS urgent
        FROM taken JOIN guestpulse.events AS e ON e.idempotency_key = taken.event_key
    ) AS work
$$;

CREATE OR REPLACE FUNCTION guestpulse.start_complaint_delivery(job uuid, token uuid)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH started AS (
        UPDATE guestpulse.complaint_outbox SET state = 'sending', lease_until = clock_timestamp() + interval '90 seconds'
        WHERE job_id = job AND state = 'claimed' AND lease_token = token AND lease_until > clock_timestamp()
        RETURNING 1
    )
    SELECT EXISTS (SELECT FROM started)
$$;

CREATE OR REPLACE FUNCTION guestpulse.finish_complaint_delivery(job uuid, token uuid, outcome text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH completed AS (
        UPDATE guestpulse.complaint_outbox SET
            state = CASE WHEN outcome = 'recheck' THEN 'sending'
                         WHEN outcome IN ('sent', 'uncertain') THEN outcome
                         WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
            available_at = CASE WHEN outcome IN ('smtp_unavailable', 'smtp_refused') AND attempts < 5
                THEN clock_timestamp() + interval '5 seconds' * (1 << greatest(attempts - 1, 0))
                ELSE available_at END,
            lease_token = CASE WHEN outcome = 'recheck' THEN lease_token ELSE NULL END,
            lease_until = CASE WHEN outcome = 'recheck' THEN clock_timestamp() + interval '5 seconds' ELSE NULL END,
            sent_at = CASE WHEN outcome = 'sent' THEN clock_timestamp() ELSE NULL END,
            last_error = CASE WHEN outcome = 'sent' THEN NULL
                              WHEN outcome IN ('recheck', 'uncertain') THEN 'unconfirmed'
                              ELSE outcome END
        WHERE job_id = job AND lease_token = token AND (
            (state = 'claimed' AND outcome = 'smtp_unavailable')
            OR (state = 'sending' AND outcome IN ('smtp_refused', 'sent', 'uncertain', 'recheck'))
        )
        RETURNING 1
    )
    SELECT EXISTS (SELECT FROM completed)
$$;

ALTER FUNCTION guestpulse.enqueue_synthetic_complaint() OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.claim_complaint() OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.start_complaint_delivery(uuid, uuid) OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.finish_complaint_delivery(uuid, uuid, text) OWNER TO guestpulse_complaint_executor;
REVOKE ALL ON FUNCTION guestpulse.enqueue_synthetic_complaint(), guestpulse.claim_complaint(),
    guestpulse.start_complaint_delivery(uuid, uuid), guestpulse.finish_complaint_delivery(uuid, uuid, text)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.claim_complaint(), guestpulse.start_complaint_delivery(uuid, uuid),
    guestpulse.finish_complaint_delivery(uuid, uuid, text) TO guestpulse_complaint_worker;

COMMIT;
