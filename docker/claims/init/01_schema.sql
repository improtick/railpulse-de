-- Claims database (simulated Fahrgastrechte back office). Runs once, on first start.
-- Every write to a business table is copied to claims.change_log by a trigger:
-- that change table is our CDC source (ADR-0005).

CREATE SCHEMA claims;
SET search_path = claims;

CREATE TABLE customer (
    customer_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name    text        NOT NULL,           -- PII
    email        text        NOT NULL UNIQUE,    -- PII
    iban         text        NOT NULL,           -- PII, payout account
    postcode     text        NOT NULL CHECK (postcode ~ '^[0-9]{5}$'),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ticket (
    ticket_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id      bigint        NOT NULL REFERENCES customer ON DELETE CASCADE,
    journey_id       text          NOT NULL,     -- OpenBoards journeyId of the delayed train
    train_category   text          NOT NULL,     -- ICE, IC, RE ...
    train_number     text          NOT NULL,
    from_eva         text          NOT NULL,
    to_eva           text          NOT NULL,     -- arrival station the delay is measured at
    planned_arrival  timestamptz   NOT NULL,
    price_eur        numeric(8, 2) NOT NULL CHECK (price_eur > 0),
    travel_class     smallint      NOT NULL CHECK (travel_class IN (1, 2)),
    created_at       timestamptz   NOT NULL DEFAULT now(),
    updated_at       timestamptz   NOT NULL DEFAULT now()
);

CREATE TABLE claim (
    claim_id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticket_id           bigint        NOT NULL REFERENCES ticket ON DELETE CASCADE,
    reported_delay_min  integer       NOT NULL CHECK (reported_delay_min >= 0),
    status              text          NOT NULL DEFAULT 'submitted'
                        CHECK (status IN ('submitted', 'approved', 'rejected', 'paid')),
    reject_reason       text,
    compensation_eur    numeric(8, 2) CHECK (compensation_eur >= 0),
    submitted_at        timestamptz   NOT NULL DEFAULT now(),
    decided_at          timestamptz,
    paid_at             timestamptz,
    updated_at          timestamptz   NOT NULL DEFAULT now()
);
CREATE INDEX claim_status_idx ON claim (status, submitted_at);

-- The change table: one row per insert, update or delete, in id order.
CREATE TABLE change_log (
    change_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_name  text        NOT NULL,
    op          char(1)     NOT NULL CHECK (op IN ('I', 'U', 'D')),
    pk          bigint      NOT NULL,
    row_data    jsonb       NOT NULL,            -- new row; the old row for deletes
    changed_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    tx_id       xid8        NOT NULL DEFAULT pg_current_xact_id()
);

CREATE FUNCTION capture_change() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    r jsonb := CASE WHEN TG_OP = 'DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
BEGIN
    INSERT INTO claims.change_log (table_name, op, pk, row_data)
    VALUES (TG_TABLE_NAME, left(TG_OP, 1), (r ->> TG_ARGV[0])::bigint, r);
    RETURN NULL;
END;
$$;

-- updated_at is set by the database, so the source can't forget it.
CREATE FUNCTION touch_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TRIGGER customer_touch BEFORE UPDATE ON customer FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER ticket_touch   BEFORE UPDATE ON ticket   FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER claim_touch    BEFORE UPDATE ON claim    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

CREATE TRIGGER customer_cdc AFTER INSERT OR UPDATE OR DELETE ON customer
    FOR EACH ROW EXECUTE FUNCTION capture_change('customer_id');
CREATE TRIGGER ticket_cdc   AFTER INSERT OR UPDATE OR DELETE ON ticket
    FOR EACH ROW EXECUTE FUNCTION capture_change('ticket_id');
CREATE TRIGGER claim_cdc    AFTER INSERT OR UPDATE OR DELETE ON claim
    FOR EACH ROW EXECUTE FUNCTION capture_change('claim_id');
