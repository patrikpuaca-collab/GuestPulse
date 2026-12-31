-- For the dedicated phone-preview database. Apply after 003 and 004.
BEGIN;

REVOKE ALL ON DATABASE guestpulse FROM PUBLIC;
GRANT INSERT (idempotency_key, event_id_source, property_id, guest_email,
              rating, sentiment, language, channel, review_invite_consent,
              eligible_for_public_review, escalate_to_manager, submitted_at)
    ON guestpulse.events TO guestpulse_inbox_executor;
GRANT SELECT (idempotency_key, sentiment, eligible_for_public_review)
    ON guestpulse.events TO guestpulse_inbox_executor;

CREATE OR REPLACE FUNCTION guestpulse.phone_preview_accept(event_id uuid, score smallint, locale text, invite boolean)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    scope text := guestpulse.inbox_property();
    event_key text := 'phone-preview:' || scope || ':' || event_id::text;
BEGIN
    IF scope IS NULL OR event_id IS NULL OR score IS NULL OR score NOT BETWEEN 1 AND 5
       OR locale IS NULL OR locale NOT IN ('en', 'hr', 'de', 'it', 'es', 'ja') OR invite IS NULL THEN
        RAISE EXCEPTION 'Invalid synthetic phone feedback' USING ERRCODE = '22023';
    END IF;
    -- Serialize the duplicate and capacity checks for this property.
    PERFORM pg_advisory_xact_lock(892514, hashtext(scope));
    IF EXISTS (SELECT FROM guestpulse.events WHERE idempotency_key = event_key) THEN
        RETURN 'linked_duplicate';
    END IF;
    IF (SELECT count(*) FROM guestpulse.events
        WHERE property_id = scope AND idempotency_key LIKE 'phone-preview:%') >= 1000 THEN
        RETURN 'full';
    END IF;
    INSERT INTO guestpulse.events
        (idempotency_key, event_id_source, property_id, guest_email, rating, sentiment,
         language, channel, review_invite_consent, eligible_for_public_review, escalate_to_manager, submitted_at)
    VALUES (event_key, 'client', scope, 'phone-preview@example.invalid', score,
            CASE WHEN score <= 2 THEN 'unhappy' WHEN score >= 4 THEN 'happy' ELSE 'neutral' END,
            locale, 'qr', invite, invite, score <= 2, clock_timestamp());
    RETURN 'linked_demo';
END;
$$;

CREATE OR REPLACE FUNCTION guestpulse.phone_preview_analytics(first_day date, end_day date)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT COALESCE(jsonb_agg(to_jsonb(daily) ORDER BY daily.day, daily.rating, daily.eligible), '[]'::jsonb)
    FROM (
        SELECT e.property_id, (e.received_at AT TIME ZONE 'UTC')::date AS day, e.rating, e.sentiment,
               false AS urgent, e.escalate_to_manager AS escalated, e.eligible_for_public_review AS eligible,
               count(*) AS count
        FROM guestpulse.events AS e
        WHERE e.property_id = guestpulse.inbox_property() AND e.idempotency_key LIKE 'phone-preview:%'
          AND e.received_at >= first_day::timestamp AT TIME ZONE 'UTC'
          AND e.received_at < end_day::timestamp AT TIME ZONE 'UTC'
        GROUP BY e.property_id, day, e.rating, e.sentiment, e.escalate_to_manager, e.eligible_for_public_review
    ) AS daily
$$;

ALTER FUNCTION guestpulse.phone_preview_accept(uuid, smallint, text, boolean) OWNER TO guestpulse_inbox_executor;
ALTER FUNCTION guestpulse.phone_preview_analytics(date, date) OWNER TO guestpulse_inbox_executor;
REVOKE ALL ON FUNCTION guestpulse.phone_preview_accept(uuid, smallint, text, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION guestpulse.phone_preview_analytics(date, date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION guestpulse.phone_preview_accept(uuid, smallint, text, boolean),
    guestpulse.phone_preview_analytics(date, date)
    TO guestpulse_inbox_villa_adriatic_01, guestpulse_inbox_hotel_lavanda, guestpulse_inbox_marina_boutique;

COMMIT;
