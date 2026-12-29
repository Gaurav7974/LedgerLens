CREATE INDEX ledger_close ON recon.ledger (merchant, recorded_at)
    INCLUDE (payment, kind, paise);
CREATE INDEX bank_close ON recon.bank (merchant, received_at)
    INCLUDE (payment, event_id, signed_paise);
