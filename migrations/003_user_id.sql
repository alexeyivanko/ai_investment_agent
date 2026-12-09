-- =========================================================
-- USER ID: раздельные портфели для нескольких пользователей
-- user_id = Telegram ID пользователя.
-- Уже существующие данные (если были) получают user_id = 0; перенести их владельцу:
--   UPDATE instruments SET user_id = <id> WHERE user_id = 0;  (и так же operations,
--   portfolio_positions, portfolio_cash_balances)
-- =========================================================

-- 1. INSTRUMENTS

ALTER TABLE instruments ADD COLUMN user_id BIGINT NOT NULL DEFAULT 0;
ALTER TABLE instruments ALTER COLUMN user_id DROP DEFAULT;

-- нужен для составных внешних ключей: инструмент и ссылающиеся на него записи
-- не могут принадлежать разным пользователям
ALTER TABLE instruments
    ADD CONSTRAINT uq_instruments_id_user UNIQUE (id, user_id);

-- тикер уникален в пределах портфеля пользователя
CREATE UNIQUE INDEX uq_instruments_user_ticker
ON instruments (user_id, upper(ticker));

-- 2. OPERATIONS

ALTER TABLE operations ADD COLUMN user_id BIGINT NOT NULL DEFAULT 0;
ALTER TABLE operations ALTER COLUMN user_id DROP DEFAULT;

ALTER TABLE operations
    ADD CONSTRAINT fk_operations_instrument_user
    FOREIGN KEY (instrument_id, user_id)
    REFERENCES instruments (id, user_id)
    ON DELETE RESTRICT;

DROP INDEX idx_operations_instrument_executed_at;

CREATE INDEX idx_operations_user_instrument_executed_at
ON operations (
    user_id,
    instrument_id,
    executed_at,
    created_at,
    id
);

-- 3. PORTFOLIO POSITIONS

ALTER TABLE portfolio_positions ADD COLUMN user_id BIGINT NOT NULL DEFAULT 0;
ALTER TABLE portfolio_positions ALTER COLUMN user_id DROP DEFAULT;

ALTER TABLE portfolio_positions
    ADD CONSTRAINT fk_positions_instrument_user
    FOREIGN KEY (instrument_id, user_id)
    REFERENCES instruments (id, user_id)
    ON DELETE RESTRICT;

CREATE INDEX idx_positions_user
ON portfolio_positions (user_id);

-- 4. PORTFOLIO CASH BALANCES

ALTER TABLE portfolio_cash_balances ADD COLUMN user_id BIGINT NOT NULL DEFAULT 0;
ALTER TABLE portfolio_cash_balances ALTER COLUMN user_id DROP DEFAULT;

ALTER TABLE portfolio_cash_balances DROP CONSTRAINT portfolio_cash_balances_pkey;
ALTER TABLE portfolio_cash_balances ADD PRIMARY KEY (user_id, currency);
