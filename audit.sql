CREATE FUNCTION recon.audit(target int, cutoff timestamptz)
RETURNS TABLE (
    payment text, expected numeric, actual numeric,
    delta numeric, replays bigint, status text
)
LANGUAGE sql STABLE AS $$
WITH ledger_totals AS (
    SELECT payment,
           SUM(CASE WHEN kind = 'refund' THEN -paise ELSE paise END) AS amount
    FROM recon.ledger
    WHERE merchant = target AND recorded_at < cutoff
    GROUP BY payment
),
bank_events AS (
    SELECT payment, event_id, signed_paise, COUNT(*) - 1 AS retries
    FROM recon.bank
    WHERE merchant = target AND received_at < cutoff
    GROUP BY payment, event_id, signed_paise
),
conflicting_ids AS (
    SELECT event_id
    FROM bank_events
    GROUP BY event_id
    HAVING COUNT(*) > 1
),
bank_totals AS (
    SELECT e.payment,
           SUM(e.signed_paise) AS amount,
           SUM(e.retries)::bigint AS retries,
           COUNT(c.event_id) AS conflicts
    FROM bank_events e
    LEFT JOIN conflicting_ids c ON e.event_id = c.event_id
    GROUP BY e.payment
),
comparison AS (
    SELECT COALESCE(l.payment, b.payment) AS payment,
           COALESCE(l.amount, 0) AS expected,
           CASE WHEN b.conflicts > 0 THEN NULL ELSE COALESCE(b.amount, 0) END AS actual,
           COALESCE(b.retries, 0) AS replays,
           l.payment IS NULL AS missing_ledger,
           b.payment IS NULL AS missing_bank
    FROM ledger_totals l
    FULL JOIN bank_totals b ON l.payment = b.payment
)
SELECT payment, expected, actual, actual - expected AS delta, replays,
       CASE
           WHEN actual IS NULL THEN 'conflicting_event'
           WHEN missing_ledger AND actual = 0 THEN 'bank_reversed'
           WHEN missing_ledger THEN 'bank_only'
           WHEN missing_bank THEN 'missing_bank'
           WHEN actual < expected THEN 'short'
           WHEN actual > expected THEN 'excess'
           ELSE 'matched'
       END AS status
FROM comparison
$$;
