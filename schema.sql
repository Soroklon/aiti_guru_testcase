-- Payment Service - Database Schema
-- PostgreSQL 15+
-- Monetary values: NUMERIC(12,2), no float rounding
-- Timestamps: TIMESTAMPTZ, always UTC

-- ENUM types

CREATE TYPE payment_status_enum AS ENUM (
    'unpaid',
    'partially_paid',
    'paid'
);

CREATE TYPE payment_type_enum AS ENUM (
    'cash',
    'acquiring'
);

-- PENDING  : created, awaiting confirmation (acquiring only)
-- COMPLETED: funds received
-- REFUNDED : returned to payer (full or partial - see payments.amount)
-- FAILED   : terminal failure, no funds moved
CREATE TYPE payment_operation_status_enum AS ENUM (
    'pending',
    'completed',
    'refunded',
    'failed'
);

-- orders

CREATE TABLE orders (
    id             UUID                  PRIMARY KEY DEFAULT gen_random_uuid(),
    title          VARCHAR(255)          NOT NULL,
    total_amount   NUMERIC(12, 2)        NOT NULL,
    payment_status payment_status_enum   NOT NULL DEFAULT 'unpaid',
    created_at     TIMESTAMPTZ           NOT NULL DEFAULT now(),

    CONSTRAINT ck_orders_total_amount_positive CHECK (total_amount > 0)
);

-- payments
-- Single-table design: cash and acquiring share one table.
-- Acquiring columns (bank_*) are NULL for cash payments.

CREATE TABLE payments (
    id              UUID                             PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id        UUID                             NOT NULL
                        REFERENCES orders(id) ON DELETE RESTRICT,
    amount          NUMERIC(12, 2)                   NOT NULL,
    payment_type    payment_type_enum                NOT NULL,
    status          payment_operation_status_enum    NOT NULL DEFAULT 'pending',

    -- Acquiring-only: NULL for cash payments
    bank_payment_id VARCHAR(255)                     UNIQUE,
    bank_status     VARCHAR(64),
    bank_paid_at    TIMESTAMPTZ,

    created_at      TIMESTAMPTZ                      NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ                      NOT NULL DEFAULT now(),

    CONSTRAINT ck_payments_amount_positive CHECK (amount > 0)
);

CREATE INDEX ix_payments_order_id        ON payments (order_id);
CREATE INDEX ix_payments_bank_payment_id ON payments (bank_payment_id);

-- Keep updated_at current automatically
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_payments_updated_at
    BEFORE UPDATE ON payments
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Example seed data
-- INSERT INTO orders (title, total_amount) VALUES
--     ('Заказ #1 - полная оплата',    1000.00),
--     ('Заказ #2 - частичная оплата', 2500.00),
--     ('Заказ #3 - не оплачен',        500.00);
