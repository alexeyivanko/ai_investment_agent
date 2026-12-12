-- =========================================================
-- 1. INSTRUMENTS
-- =========================================================

CREATE TABLE instruments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker VARCHAR(16) NOT NULL,
    company VARCHAR(255) NOT NULL,
    invest_idea TEXT,
    target_weight NUMERIC(7,4)
        CHECK (
            target_weight IS NULL
            OR target_weight BETWEEN 0 AND 100
        ),
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE'
        CHECK (
            status IN ('ACTIVE', 'ARCHIVED')
        )
);

-- =========================================================
-- 2. OPERATION TYPE
-- =========================================================

CREATE TABLE operation_type (
    id SMALLINT PRIMARY KEY,
    operation VARCHAR(20) NOT NULL UNIQUE
);

INSERT INTO operation_type (id, operation)
VALUES
    (1, 'BUY'),
    (2, 'SELL'),
    (3, 'DIVIDENDS'),
    (4, 'SPLIT'),
    (5, 'DEPOSIT'),
    (6, 'WITHDRAWAL');


-- =========================================================
-- 3. OPERATIONS
-- =========================================================

CREATE TABLE operations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    instrument_id UUID
        REFERENCES instruments(id)
        ON DELETE RESTRICT,
    operation_type_id SMALLINT NOT NULL
        REFERENCES operation_type(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    shares NUMERIC(20,8),
    price_per_share NUMERIC(20,8),
    cash_amount NUMERIC(20,8),
    currency VARCHAR(3),
    exchange_rate NUMERIC(20,10),
    split_numerator INTEGER,
    split_denominator INTEGER,
    canceled BOOLEAN NOT NULL DEFAULT FALSE,

    -- General numerical validation

    CONSTRAINT chk_operations_shares_positive
        CHECK (shares IS NULL OR shares > 0),

    CONSTRAINT chk_operations_price_positive
        CHECK (price_per_share IS NULL OR price_per_share > 0),

    CONSTRAINT chk_operations_cash_positive
        CHECK (cash_amount IS NULL OR cash_amount > 0),

    CONSTRAINT chk_operations_exchange_rate_positive
        CHECK (exchange_rate IS NULL OR exchange_rate > 0),

    CONSTRAINT chk_operations_currency_format
        CHECK (
            currency IS NULL
            OR currency ~ '^[A-Z]{3}$'
        ),

    CONSTRAINT chk_operations_split_ratio
        CHECK (
            (
                split_numerator IS NULL
                AND split_denominator IS NULL
            )
            OR
            (
                split_numerator > 0
                AND split_denominator > 0
            )
        ),

    -- Currency / exchange rate validation

    CONSTRAINT chk_operations_currency_exchange
        CHECK (
            (
                currency IS NULL
                AND exchange_rate IS NULL
            )
            OR
            (
                currency = 'USD'
                AND exchange_rate IS NULL
            )
            OR
            (
                currency <> 'USD'
                AND exchange_rate > 0
            )
        ),

    -- Operation-specific validation

    CONSTRAINT chk_operations_attributes
        CHECK (
            -- BUY / SELL
            (
                operation_type_id IN (1, 2)
                AND instrument_id IS NOT NULL
                AND shares IS NOT NULL
                AND price_per_share IS NOT NULL
                AND cash_amount IS NOT NULL
                AND currency IS NOT NULL
                AND split_numerator IS NULL
                AND split_denominator IS NULL
            )

            OR
            -- DIVIDENDS
            (
                operation_type_id = 3
                AND instrument_id IS NOT NULL
                AND shares IS NULL
                AND price_per_share IS NULL
                AND cash_amount IS NOT NULL
                AND currency IS NOT NULL
                AND split_numerator IS NULL
                AND split_denominator IS NULL
            )

            OR
            -- SPLIT
            (
                operation_type_id = 4
                AND instrument_id IS NOT NULL
                AND shares IS NULL
                AND price_per_share IS NULL
                AND cash_amount IS NULL
                AND currency IS NULL
                AND exchange_rate IS NULL
                AND split_numerator IS NOT NULL
                AND split_denominator IS NOT NULL
            )

            OR
            -- DEPOSIT / WITHDRAWAL
            (
                operation_type_id IN (5, 6)
                AND instrument_id IS NULL
                AND shares IS NULL
                AND price_per_share IS NULL
                AND cash_amount IS NOT NULL
                AND currency IS NOT NULL
                AND split_numerator IS NULL
                AND split_denominator IS NULL
            )
        )
);

-- Index for chronological instrument history

CREATE INDEX idx_operations_instrument_executed_at
ON operations (
    instrument_id,
    executed_at,
    created_at,
    id
);

-- =========================================================
-- 4. PORTFOLIO POSITIONS
-- =========================================================

CREATE TABLE portfolio_positions (
    instrument_id UUID PRIMARY KEY
        REFERENCES instruments(id)
        ON DELETE RESTRICT,
    shares NUMERIC(20,8) NOT NULL DEFAULT 0,
    avg_cost_usd NUMERIC(20,8) NOT NULL DEFAULT 0,
    realized_pnl_usd NUMERIC(20,8) NOT NULL DEFAULT 0,
    dividends_usd NUMERIC(20,8) NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_positions_shares_nonnegative
        CHECK (shares >= 0),

    CONSTRAINT chk_positions_avg_cost_nonnegative
        CHECK (avg_cost_usd >= 0),

    CONSTRAINT chk_positions_zero_shares_cost
        CHECK (
            shares > 0
            OR avg_cost_usd = 0
        ),

    CONSTRAINT chk_positions_dividends_nonnegative
        CHECK (dividends_usd >= 0)
);

-- =========================================================
-- 5. PORTFOLIO CASH BALANCES
-- =========================================================

CREATE TABLE portfolio_cash_balances (
    currency VARCHAR(3) PRIMARY KEY,
    cash_balance NUMERIC(20,8) NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_cash_currency_format
        CHECK (currency ~ '^[A-Z]{3}$')
);
