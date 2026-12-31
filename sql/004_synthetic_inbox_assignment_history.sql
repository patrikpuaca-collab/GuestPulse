-- Apply after 003 as the administrator of the disposable GuestPulse database.
BEGIN;

ALTER TABLE guestpulse.feedback_follow_up
    ADD COLUMN IF NOT EXISTS assigned_to text CHECK (assigned_to ~ '^[a-z0-9][a-z0-9_.-]{2,39}$');

CREATE TABLE IF NOT EXISTS guestpulse.feedback_status_history (
    property_id text NOT NULL,
    inbox_id uuid NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    previous_status text NOT NULL CHECK (previous_status IN ('open', 'in_progress', 'resolved')),
    status text NOT NULL CHECK (status IN ('open', 'in_progress', 'resolved')),
    changed_at timestamptz NOT NULL,
    changed_by text NOT NULL,
    PRIMARY KEY (property_id, inbox_id, revision),
    FOREIGN KEY (property_id, inbox_id)
        REFERENCES guestpulse.feedback_follow_up (property_id, inbox_id) ON DELETE CASCADE,
    CHECK (previous_status <> status)
);

REVOKE ALL ON guestpulse.feedback_status_history FROM PUBLIC;
GRANT SELECT, INSERT ON guestpulse.feedback_status_history TO guestpulse_inbox_executor;

CREATE OR REPLACE FUNCTION guestpulse.record_feedback_status_change()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    INSERT INTO guestpulse.feedback_status_history
        (property_id, inbox_id, revision, previous_status, status, changed_at, changed_by)
    VALUES (NEW.property_id, NEW.inbox_id, NEW.revision, OLD.status, NEW.status, NEW.updated_at, NEW.updated_by);
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION guestpulse.record_feedback_status_change() FROM PUBLIC;
CREATE OR REPLACE TRIGGER record_feedback_status_change
    AFTER UPDATE OF status ON guestpulse.feedback_follow_up
    FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status)
    EXECUTE FUNCTION guestpulse.record_feedback_status_change();

CREATE OR REPLACE FUNCTION guestpulse.inbox_entries()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT COALESCE(jsonb_agg(to_jsonb(filtered) ORDER BY filtered.received_at DESC, filtered.id DESC), '[]'::jsonb)
    FROM (
        SELECT replace(e.inbox_id::text, '-', '') AS id, e.property_id, e.received_at, e.rating,
               e.language, e.escalate_to_manager AS flagged, COALESCE(f.status, 'open') AS status,
               COALESCE(f.revision, 0) AS revision, f.updated_at, f.updated_by, f.assigned_to
        FROM guestpulse.events AS e
        LEFT JOIN guestpulse.feedback_follow_up AS f USING (property_id, inbox_id)
        WHERE e.property_id = guestpulse.inbox_property()
          AND lower(e.guest_email) LIKE '%@example.invalid'
        ORDER BY e.received_at DESC, e.inbox_id DESC
        LIMIT 100
    ) AS filtered
$$;

CREATE OR REPLACE FUNCTION guestpulse.inbox_assign(item uuid, expected bigint, assignee text, actor text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    scope text := guestpulse.inbox_property();
    current_assignment text;
    current_revision bigint;
BEGIN
    IF item IS NULL OR expected IS NULL OR expected NOT BETWEEN 0 AND 9007199254740991
       OR (assignee IS NOT NULL AND assignee !~ '^[a-z0-9][a-z0-9_.-]{2,39}$')
       OR actor IS NULL OR actor !~ '^[a-z0-9][a-z0-9_.-]{2,39}$' THEN
        RAISE EXCEPTION 'Invalid assignment request' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (
        SELECT FROM guestpulse.events
        WHERE property_id = scope AND inbox_id = item AND lower(guest_email) LIKE '%@example.invalid'
    ) THEN
        RETURN 'missing';
    END IF;
    INSERT INTO guestpulse.feedback_follow_up (property_id, inbox_id) VALUES (scope, item)
    ON CONFLICT (property_id, inbox_id) DO NOTHING;
    SELECT assigned_to, revision INTO STRICT current_assignment, current_revision
    FROM guestpulse.feedback_follow_up WHERE property_id = scope AND inbox_id = item
    FOR UPDATE;
    IF current_revision <> expected THEN
        RETURN 'conflict';
    END IF;
    IF current_assignment IS DISTINCT FROM assignee THEN
        UPDATE guestpulse.feedback_follow_up
        SET assigned_to = assignee, revision = revision + 1, updated_at = clock_timestamp(), updated_by = actor
        WHERE property_id = scope AND inbox_id = item;
    END IF;
    RETURN 'saved';
END;
$$;

CREATE OR REPLACE FUNCTION guestpulse.inbox_status_history(item uuid, before_revision bigint)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT CASE WHEN EXISTS (
        SELECT FROM guestpulse.events
        WHERE property_id = guestpulse.inbox_property() AND inbox_id = item
          AND lower(guest_email) LIKE '%@example.invalid'
    ) THEN (
        SELECT COALESCE(jsonb_agg(to_jsonb(page) ORDER BY page.revision DESC), '[]'::jsonb)
        FROM (
            SELECT revision, previous_status, status, changed_at, changed_by
            FROM guestpulse.feedback_status_history
            WHERE property_id = guestpulse.inbox_property() AND inbox_id = item
              AND (before_revision IS NULL OR revision < before_revision)
            ORDER BY revision DESC
            LIMIT 51
        ) AS page
    ) ELSE 'null'::jsonb END
$$;

ALTER FUNCTION guestpulse.inbox_assign(uuid, bigint, text, text) OWNER TO guestpulse_inbox_executor;
ALTER FUNCTION guestpulse.inbox_status_history(uuid, bigint) OWNER TO guestpulse_inbox_executor;
REVOKE ALL ON FUNCTION guestpulse.inbox_assign(uuid, bigint, text, text),
    guestpulse.inbox_status_history(uuid, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.inbox_assign(uuid, bigint, text, text),
    guestpulse.inbox_status_history(uuid, bigint) TO
    guestpulse_inbox_villa_adriatic_01, guestpulse_inbox_hotel_lavanda, guestpulse_inbox_marina_boutique;

COMMIT;
