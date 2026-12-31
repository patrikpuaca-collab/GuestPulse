-- A single audited manual requeue for a confirmed synthetic delivery failure.
BEGIN;

ALTER TABLE guestpulse.complaint_outbox
    ADD COLUMN IF NOT EXISTS manual_retries smallint NOT NULL DEFAULT 0 CHECK (manual_retries BETWEEN 0 AND 1),
    ADD COLUMN IF NOT EXISTS last_retried_at timestamptz,
    ADD COLUMN IF NOT EXISTS last_retried_by text;

DO $roles$
DECLARE
    login_name text;
BEGIN
    FOREACH login_name IN ARRAY ARRAY[
        'guestpulse_delivery_villa_adriatic_01',
        'guestpulse_delivery_hotel_lavanda',
        'guestpulse_delivery_marina_boutique'
    ] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = login_name) THEN
            EXECUTE format('CREATE ROLE %I LOGIN PASSWORD NULL', login_name);
        END IF;
        EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), login_name);
        EXECUTE format('GRANT USAGE ON SCHEMA guestpulse TO %I', login_name);
    END LOOP;
END;
$roles$;

GRANT SELECT (received_at) ON guestpulse.events TO guestpulse_complaint_executor;

CREATE OR REPLACE FUNCTION guestpulse.delivery_property()
RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT CASE session_user
        WHEN 'guestpulse_delivery_villa_adriatic_01' THEN 'villa_adriatic_01'
        WHEN 'guestpulse_delivery_hotel_lavanda' THEN 'hotel_lavanda'
        WHEN 'guestpulse_delivery_marina_boutique' THEN 'marina_boutique'
    END
$$;
REVOKE ALL ON FUNCTION guestpulse.delivery_property() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.delivery_property() TO guestpulse_complaint_executor;

CREATE OR REPLACE FUNCTION guestpulse.confirmed_complaint_failure(delivery_state text, error_code text,
    attempt_count integer, retry_count integer)
RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT delivery_state = 'failed' AND COALESCE(error_code IN ('smtp_unavailable', 'smtp_refused'), false)
        AND attempt_count = 5 AND retry_count = 0
$$;
REVOKE ALL ON FUNCTION guestpulse.confirmed_complaint_failure(text, text, integer, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.confirmed_complaint_failure(text, text, integer, integer)
    TO guestpulse_complaint_executor;

CREATE OR REPLACE FUNCTION guestpulse.complaint_delivery_issues()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT COALESCE(jsonb_agg(to_jsonb(filtered) ORDER BY filtered.received_at DESC, filtered.id DESC), '[]'::jsonb)
    FROM (
        SELECT replace(o.job_id::text, '-', '') AS id, e.property_id,
               replace(e.inbox_id::text, '-', '') AS inbox_id, e.received_at, o.state,
               o.attempts, o.last_error, o.manual_retries, o.last_retried_at, o.last_retried_by,
               guestpulse.confirmed_complaint_failure(o.state, o.last_error, o.attempts, o.manual_retries) AS retryable
        FROM guestpulse.complaint_outbox AS o JOIN guestpulse.events AS e ON e.idempotency_key = o.event_key
        WHERE e.property_id = guestpulse.delivery_property() AND o.state IN ('failed', 'uncertain')
        ORDER BY e.received_at DESC, o.job_id DESC
        LIMIT 100
    ) AS filtered
$$;

CREATE OR REPLACE FUNCTION guestpulse.retry_confirmed_complaint(job uuid, actor text)
RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH scoped AS (
        SELECT o.job_id FROM guestpulse.complaint_outbox AS o
        JOIN guestpulse.events AS e ON e.idempotency_key = o.event_key
        WHERE o.job_id = job AND e.property_id = guestpulse.delivery_property()
    ), requeued AS (
        UPDATE guestpulse.complaint_outbox AS o SET state = 'pending', attempts = 0,
            available_at = clock_timestamp(), last_error = NULL, manual_retries = manual_retries + 1,
            last_retried_at = clock_timestamp(), last_retried_by = actor
        FROM scoped WHERE o.job_id = scoped.job_id
          AND actor ~ '^[a-z0-9][a-z0-9_.-]{2,39}$'
          AND guestpulse.confirmed_complaint_failure(o.state, o.last_error, o.attempts, o.manual_retries)
        RETURNING 1
    )
    SELECT CASE WHEN EXISTS (SELECT FROM requeued) THEN 'queued'
                WHEN EXISTS (SELECT FROM scoped) THEN 'conflict' ELSE 'missing' END
$$;

ALTER FUNCTION guestpulse.complaint_delivery_issues() OWNER TO guestpulse_complaint_executor;
ALTER FUNCTION guestpulse.retry_confirmed_complaint(uuid, text) OWNER TO guestpulse_complaint_executor;
REVOKE ALL ON FUNCTION guestpulse.complaint_delivery_issues(), guestpulse.retry_confirmed_complaint(uuid, text)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.complaint_delivery_issues(), guestpulse.retry_confirmed_complaint(uuid, text)
    TO guestpulse_delivery_villa_adriatic_01, guestpulse_delivery_hotel_lavanda, guestpulse_delivery_marina_boutique;

COMMIT;
