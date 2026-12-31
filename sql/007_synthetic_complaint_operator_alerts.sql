-- One durable synthetic operator alert per complaint delivery cycle.
BEGIN;

CREATE TABLE IF NOT EXISTS guestpulse.complaint_operator_alerts (
    complaint_job_id uuid NOT NULL REFERENCES guestpulse.complaint_outbox (job_id) ON DELETE CASCADE,
    delivery_cycle smallint NOT NULL CHECK (delivery_cycle BETWEEN 0 AND 1),
    incident_state text NOT NULL CHECK (incident_state IN ('failed', 'uncertain')),
    incident_attempts integer NOT NULL CHECK (incident_attempts BETWEEN 0 AND 5),
    incident_error text CHECK (incident_error IN ('smtp_unavailable', 'smtp_refused', 'unconfirmed', 'worker_interrupted')),
    job_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    state text NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'claimed', 'sending', 'sent', 'failed', 'uncertain')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    lease_token uuid,
    lease_until timestamptz,
    sent_at timestamptz,
    last_error text CHECK (last_error IN ('smtp_unavailable', 'smtp_refused', 'unconfirmed', 'worker_interrupted')),
    PRIMARY KEY (complaint_job_id, delivery_cycle),
    CHECK ((state IN ('claimed', 'sending') AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
           OR (state NOT IN ('claimed', 'sending') AND lease_token IS NULL AND lease_until IS NULL)),
    CHECK ((state = 'sent') = (sent_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS complaint_operator_alerts_pending
    ON guestpulse.complaint_operator_alerts (available_at, job_id) WHERE state = 'pending';
CREATE INDEX IF NOT EXISTS complaint_operator_alerts_leases
    ON guestpulse.complaint_operator_alerts (lease_until, job_id) WHERE state IN ('claimed', 'sending');

REVOKE ALL ON guestpulse.complaint_operator_alerts FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON guestpulse.complaint_operator_alerts TO guestpulse_complaint_executor;

CREATE OR REPLACE FUNCTION guestpulse.enqueue_complaint_operator_alert()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    INSERT INTO guestpulse.complaint_operator_alerts
        (complaint_job_id, delivery_cycle, incident_state, incident_attempts, incident_error)
    VALUES (NEW.job_id, NEW.manual_retries, NEW.state, NEW.attempts, NEW.last_error)
    ON CONFLICT (complaint_job_id, delivery_cycle) DO NOTHING;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER enqueue_complaint_operator_alert
    AFTER UPDATE OF state ON guestpulse.complaint_outbox FOR EACH ROW
    WHEN (OLD.state IS DISTINCT FROM NEW.state AND NEW.state IN ('failed', 'uncertain'))
    EXECUTE FUNCTION guestpulse.enqueue_complaint_operator_alert();

-- Existing failed/uncertain synthetic complaints need the same attention.
INSERT INTO guestpulse.complaint_operator_alerts
    (complaint_job_id, delivery_cycle, incident_state, incident_attempts, incident_error)
SELECT job_id, manual_retries, state, attempts, last_error
FROM guestpulse.complaint_outbox WHERE state IN ('failed', 'uncertain')
ON CONFLICT (complaint_job_id, delivery_cycle) DO NOTHING;

CREATE OR REPLACE FUNCTION guestpulse.claim_complaint_operator_alert()
RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH candidate AS (
        SELECT job_id, state, attempts >= 5 AND state <> 'sending' AS exhausted
        FROM guestpulse.complaint_operator_alerts
        WHERE (state = 'pending' AND available_at <= clock_timestamp())
           OR (state IN ('claimed', 'sending') AND lease_until <= clock_timestamp())
        ORDER BY COALESCE(lease_until, available_at), job_id
        LIMIT 1 FOR UPDATE SKIP LOCKED
    ), taken AS (
        UPDATE guestpulse.complaint_operator_alerts AS a
        SET state = CASE WHEN c.exhausted THEN 'failed' WHEN c.state = 'sending' THEN 'sending' ELSE 'claimed' END,
            attempts = CASE WHEN c.exhausted OR c.state = 'sending' THEN a.attempts ELSE a.attempts + 1 END,
            lease_token = CASE WHEN c.exhausted THEN NULL ELSE gen_random_uuid() END,
            lease_until = CASE WHEN c.exhausted THEN NULL ELSE clock_timestamp() + interval '90 seconds' END,
            last_error = CASE WHEN c.exhausted THEN 'worker_interrupted' ELSE a.last_error END
        FROM candidate AS c WHERE a.job_id = c.job_id
        RETURNING a.job_id, a.complaint_job_id, a.state, a.lease_token, a.delivery_cycle,
                  a.incident_state, a.incident_attempts, a.incident_error
    )
    SELECT to_jsonb(work) FROM (
        SELECT taken.*, e.property_id, e.inbox_id
        FROM taken JOIN guestpulse.complaint_outbox AS o ON o.job_id = taken.complaint_job_id
        JOIN guestpulse.events AS e ON e.idempotency_key = o.event_key
    ) AS work
$$;

CREATE OR REPLACE FUNCTION guestpulse.start_complaint_operator_alert(job uuid, token uuid)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH started AS (
        UPDATE guestpulse.complaint_operator_alerts SET state = 'sending',
            lease_until = clock_timestamp() + interval '90 seconds'
        WHERE job_id = job AND state = 'claimed' AND lease_token = token AND lease_until > clock_timestamp()
        RETURNING 1
    )
    SELECT EXISTS (SELECT FROM started)
$$;

CREATE OR REPLACE FUNCTION guestpulse.finish_complaint_operator_alert(job uuid, token uuid, outcome text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH completed AS (
        UPDATE guestpulse.complaint_operator_alerts SET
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
                              WHEN outcome IN ('recheck', 'uncertain') THEN 'unconfirmed' ELSE outcome END
        WHERE job_id = job AND lease_token = token AND (
            (state = 'claimed' AND outcome = 'smtp_unavailable')
            OR (state = 'sending' AND outcome IN ('smtp_refused', 'sent', 'uncertain', 'recheck'))
        )
        RETURNING 1
    )
    SELECT EXISTS (SELECT FROM completed)
$$;

ALTER FUNCTION guestpulse.enqueue_complaint_operator_alert() OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.claim_complaint_operator_alert() OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.start_complaint_operator_alert(uuid, uuid) OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.finish_complaint_operator_alert(uuid, uuid, text) OWNER TO guestpulse_complaint_executor;
REVOKE ALL ON FUNCTION guestpulse.enqueue_complaint_operator_alert(), guestpulse.claim_complaint_operator_alert(),
    guestpulse.start_complaint_operator_alert(uuid, uuid), guestpulse.finish_complaint_operator_alert(uuid, uuid, text)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.claim_complaint_operator_alert(),
    guestpulse.start_complaint_operator_alert(uuid, uuid), guestpulse.finish_complaint_operator_alert(uuid, uuid, text)
    TO guestpulse_complaint_worker;

COMMIT;
