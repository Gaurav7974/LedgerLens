INSERT INTO recon.ledger (merchant,payment,kind,paise,recorded_at)
SELECT 1 + i % 1000, 'P' || (i / 1000), 'capture', 10000 + i % 7919,
       timestamptz '2026-12-01 00:00+05:30' + (i % 86400) * interval '1 second'
FROM generate_series(0,499999) AS g(i);

INSERT INTO recon.bank (merchant,payment,event_id,signed_paise,received_at)
SELECT merchant,payment,'B' || entry_id,paise,recorded_at + interval '1 hour'
FROM recon.ledger;

INSERT INTO recon.ledger (merchant,payment,kind,paise,recorded_at)
SELECT 42, ref, kind, amount, '2026-12-02 12:00+05:30'
FROM (VALUES ('A','capture',10000), ('B','capture',10000),
             ('C','capture',12000), ('C','refund',2000),
             ('D','capture',5000), ('E','capture',8000),
             ('F','capture',3000), ('G','capture',3000)) v(ref,kind,amount);

INSERT INTO recon.bank (merchant,payment,event_id,signed_paise,received_at)
SELECT 42, ref, id, amount, '2026-12-02 16:00+05:30'
FROM (VALUES ('A','a',9000), ('B','b',11000),
             ('C','c1',7000), ('C','c2',5000), ('C','c3',-2000),
             ('E','e',8000), ('E','e',8000), ('X','x',5000),
             ('F','f',3000), ('G','g',3000)) v(ref,id,amount);

-- These arrive at the exact IST close, hence belong to the next snapshot.
INSERT INTO recon.bank (merchant,payment,event_id,signed_paise,received_at)
VALUES (42,'D','d',5000,'2026-12-03 00:00+05:30'),
       (42,'X','x-reversal',-5000,'2026-12-03 00:00+05:30');
