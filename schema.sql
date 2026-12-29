CREATE SCHEMA recon;
CREATE TABLE recon.ledger (
    entry_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant int NOT NULL,
    payment text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('capture','refund')),
    paise bigint NOT NULL CHECK (paise > 0),
    recorded_at timestamptz NOT NULL
);

-- Delivery IDs change on retry. Bank event IDs do not.
CREATE TABLE recon.bank (
    delivery_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant int NOT NULL,
    payment text NOT NULL,
    event_id text NOT NULL,
    signed_paise bigint NOT NULL CHECK (signed_paise <> 0),
    received_at timestamptz NOT NULL
);
