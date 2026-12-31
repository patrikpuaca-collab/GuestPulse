-- Apply as the administrator of the disposable GuestPulse PostgreSQL database.
BEGIN;

ALTER TABLE guestpulse.events ADD COLUMN IF NOT EXISTS inbox_id uuid NOT NULL DEFAULT gen_random_uuid();
CREATE UNIQUE INDEX IF NOT EXISTS events_property_inbox_id
    ON guestpulse.events (property_id, inbox_id);
CREATE INDEX IF NOT EXISTS events_synthetic_inbox_recent
    ON guestpulse.events (property_id, received_at DESC, inbox_id DESC)
    WHERE ends_with(lower(guest_email), '@example.invalid');

CREATE TABLE IF NOT EXISTS guestpulse.feedback_follow_up (
    property_id text NOT NULL,
    inbox_id uuid NOT NULL,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved')),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision BETWEEN 0 AND 9007199254740991),
    updated_at timestamptz,
    updated_by text,
    PRIMARY KEY (property_id, inbox_id),
    FOREIGN KEY (property_id, inbox_id) REFERENCES guestpulse.events (property_id, inbox_id) ON DELETE CASCADE,
    CHECK ((revision = 0 AND status = 'open' AND updated_at IS NULL AND updated_by IS NULL)
           OR (revision > 0 AND updated_at IS NOT NULL AND updated_by IS NOT NULL))
);

-- Only the trusted local Docker operator can choose which passwordless socket
-- login to use. PostgreSQL binds each login to exactly one fictional property.
DO $roles$
DECLARE
    login_name text;
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'guestpulse_inbox_executor') THEN
        CREATE ROLE guestpulse_inbox_executor NOLOGIN;
    END IF;
    FOREACH login_name IN ARRAY ARRAY[
        'guestpulse_inbox_villa_adriatic_01',
        'guestpulse_inbox_hotel_lavanda',
        'guestpulse_inbox_marina_boutique'
    ] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = login_name) THEN
            EXECUTE format('CREATE ROLE %I LOGIN PASSWORD NULL', login_name);
        END IF;
        EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), login_name);
    END LOOP;
END;
$roles$;

REVOKE ALL ON guestpulse.feedback_follow_up FROM PUBLIC;
GRANT USAGE ON SCHEMA guestpulse TO guestpulse_inbox_executor;
GRANT SELECT (property_id, inbox_id, guest_email, received_at, rating, language, escalate_to_manager)
    ON guestpulse.events TO guestpulse_inbox_executor;
GRANT SELECT, INSERT, UPDATE ON guestpulse.feedback_follow_up TO guestpulse_inbox_executor;

CREATE OR REPLACE FUNCTION guestpulse.inbox_property()
RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT CASE session_user
        WHEN 'guestpulse_inbox_villa_adriatic_01' THEN 'villa_adriatic_01'
        WHEN 'guestpulse_inbox_hotel_lavanda' THEN 'hotel_lavanda'
        WHEN 'guestpulse_inbox_marina_boutique' THEN 'marina_boutique'
    END
$$;
REVOKE ALL ON FUNCTION guestpulse.inbox_property() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.inbox_property() TO guestpulse_inbox_executor;

CREATE OR REPLACE FUNCTION guestpulse.inbox_entries()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT COALESCE(jsonb_agg(to_jsonb(filtered) ORDER BY filtered.received_at DESC, filtered.id DESC), '[]'::jsonb)
    FROM (
        SELECT replace(e.inbox_id::text, '-', '') AS id, e.property_id, e.received_at, e.rating,
               e.language, e.escalate_to_manager AS flagged, COALESCE(f.status, 'open') AS status,
               COALESCE(f.revision, 0) AS revision, f.updated_at, f.updated_by
        FROM guestpulse.events AS e
        LEFT JOIN guestpulse.feedback_follow_up AS f USING (property_id, inbox_id)
        WHERE e.property_id = guestpulse.inbox_property()
          AND ends_with(lower(e.guest_email), '@example.invalid')
        ORDER BY e.received_at DESC, e.inbox_id DESC
        LIMIT 100
    ) AS filtered
$$;

CREATE OR REPLACE FUNCTION guestpulse.inbox_update(item uuid, expected bigint, next_status text, actor text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    scope text := guestpulse.inbox_property();
    current_status text;
    current_revision bigint;
BEGIN
    IF item IS NULL OR expected IS NULL OR expected NOT BETWEEN 0 AND 9007199254740991
       OR next_status IS NULL OR next_status NOT IN ('open', 'in_progress', 'resolved')
       OR actor IS NULL OR actor !~ '^[a-z0-9][a-z0-9_.-]{2,39}$' THEN
        RAISE EXCEPTION 'Invalid follow-up request' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (
        SELECT FROM guestpulse.events
        WHERE property_id = scope AND inbox_id = item AND ends_with(lower(guest_email), '@example.invalid')
    ) THEN
        RETURN 'missing';
    END IF;

    INSERT INTO guestpulse.feedback_follow_up (property_id, inbox_id) VALUES (scope, item)
    ON CONFLICT (property_id, inbox_id) DO NOTHING;
    SELECT status, revision INTO STRICT current_status, current_revision
    FROM guestpulse.feedback_follow_up WHERE property_id = scope AND inbox_id = item
    FOR UPDATE;

    IF current_revision <> expected THEN
        RETURN 'conflict';
    END IF;
    IF current_status <> next_status THEN
        UPDATE guestpulse.feedback_follow_up
        SET status = next_status, revision = revision + 1, updated_at = clock_timestamp(), updated_by = actor
        WHERE property_id = scope AND inbox_id = item;
    END IF;
    RETURN 'saved';
END;
$$;

ALTER FUNCTION guestpulse.inbox_entries() OWNER TO guestpulse_inbox_executor;
ALTER FUNCTION guestpulse.inbox_update(uuid, bigint, text, text) OWNER TO guestpulse_inbox_executor;
REVOKE ALL ON FUNCTION guestpulse.inbox_entries(), guestpulse.inbox_update(uuid, bigint, text, text) FROM PUBLIC;
GRANT USAGE ON SCHEMA guestpulse TO
    guestpulse_inbox_villa_adriatic_01, guestpulse_inbox_hotel_lavanda, guestpulse_inbox_marina_boutique;
GRANT EXECUTE ON FUNCTION guestpulse.inbox_entries(), guestpulse.inbox_update(uuid, bigint, text, text) TO
    guestpulse_inbox_villa_adriatic_01, guestpulse_inbox_hotel_lavanda, guestpulse_inbox_marina_boutique;

COMMIT;
