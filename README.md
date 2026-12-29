# LedgerLens

**Four discrepancies. Zero net difference.** LedgerLens compares a merchant’s ledger with bank deliveries at a reporting cutoff. The example uses synthetic INR payments, PostgreSQL and a Python benchmark runner.

[Audit SQL](audit.sql) · [Review queue](results/review.csv) · [Query plans](#measured-trade-off) · [Run locally](#reproduce)

![Benchmark comparison: 58.889 ms before indexing and 1.761 ms after](evidence/summary.png)

[Watch the 20-second walkthrough](evidence/demo.mp4) · [Reconciliation design and controls](evidence/design.md)

## What the totals hide

Merchant 42, close of 2 December 2026 IST. Amounts here are rupees; the database and CSV use integer paise. Delta = bank minus ledger.

|Reference|Ledger|Bank|Delta|Decision|
|---|---:|---:|---:|---|
|A|100|90|−10|Investigate underpayment|
|B|100|110|+10|Investigate excess|
|D|50|0|−50|No bank record yet; check next feed|
|X|0|50|+50|Unmatched bank credit; investigate origin|
|E|80|80|0|One replay suppressed; retain delivery history|

The four differences cancel. Their absolute sum is ₹120, **not** a ₹120 loss. At the next snapshot D arrives and X reverses. A and B stay unresolved. The feed has no fee, settlement-calendar or chargeback model; a missing entry is a review item, not proof of a late or fraudulent payment.

## Read the query in steps

Start with one question: how much should the bank have paid for each payment ID?

```sql
SELECT payment,
       SUM(CASE WHEN kind = 'refund' THEN -paise ELSE paise END) AS expected
FROM recon.ledger
WHERE merchant = 42 AND recorded_at < '2026-12-03 00:00+05:30'
GROUP BY payment;
```

For payment C, a ₹120 capture minus a ₹20 refund gives ₹100. The [full query](audit.sql) names that first result `ledger_totals`. Each name after `WITH` is a temporary result used by the next step:

1. `bank_events` groups identical deliveries so retries count once.
2. `conflicting_ids` finds IDs with more than one distinct version. Their amounts cannot be trusted.
3. `bank_totals` adds the bank amounts per payment.
4. `comparison` uses a `FULL JOIN` to keep payments missing from either side. The final `CASE` labels each result.

## Reproduce

Tested locally on Windows with Python 3.14, PostgreSQL 18.4 and psycopg 3.3.4. Use a non-administrator account with permission to run local PostgreSQL binaries. From the project directory in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PGBIN = 'C:\Program Files\PostgreSQL\18\bin'
.\.venv\Scripts\python.exe run.py
```

On Linux or macOS, with the PostgreSQL server tools installed:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PGBIN="$(pg_config --bindir)" .venv/bin/python run.py
```

The runner starts an isolated PostgreSQL cluster on loopback with a random password, runs the checks, then removes the cluster. It writes your measurements to `local-results/`, leaving the saved benchmark in `results/` intact. A successful run compares 508 payments and writes `review.csv`, `before.json`, `after.json` and `summary.json`. Execution times vary by machine.

## Design choices

1. [Schema](schema.sql) and [fixtures](seed.sql): 500,008 ledger entries and 500,012 deliveries across 1,000 merchants. Payment numbers repeat across merchants. Captures and refunds are separate entries; bank credits and debits are signed. A retry receives a new delivery ID.
2. [Audit](audit.sql): filter each source by merchant and an exclusive timestamp **before** grouping. Collapse identical bank events, flag event IDs with multiple payloads and leave their amounts unknown. Never treat an unknown delta as zero in a financial sign-off. Group each side separately, then full-join at payment level. Joining raw rows for C would multiply two ledger entries by three bank events. The correct net on each side is ₹100.
3. [Indexes](indexes.sql): put the merchant equality key before the time range, including the fields needed for grouping. The selected merchant accounts for roughly 0.1% of the rows. Do not assume the same improvement for a full portfolio scan.
4. [Runner and tests](run.py): compare every ordered result before and after indexing, check the late cutoff and reversal, and inject conflicting event IDs inside a rolled-back transaction. A reporting role reads only the aggregate materialized snapshot; direct bank reads and ledger deletes must fail. Refreshing a snapshot after corrections is an owner's responsibility.

## Measured trade-off

[Benchmark data](results/summary.json) · [Before plan](results/before.json) · [After plan](results/after.json)

One local run, same SQL and data, one warm-up result query per phase followed by seven `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)` runs. Values are server execution time, not API latency. The plans saved are the median runs.

|Metric|Before|After|
|---|---:|---:|
|Median execution|58.889 ms|1.761 ms|
|Shared block hits + reads|9,144|15|
|Access path on both sources|Sequential scan|Index-only scan|
|Result rows|508|508|

The 33.4× ratio is specific to this fixture and machine. The two extra indexes occupy 58,810,368 bytes (56.1 MiB). The lab vacuumed the tables before benchmarking; on a busy table, visibility checks may require heap access. Index maintenance adds write work that this read benchmark did not measure. Shared block accesses are not physical disk reads.

## Reference implementations reviewed

- [Settlement matching](https://github.com/OmarAhmedAbdelfattah/payments-reconciliation-analytics/blob/e67a41b325c3094117e595898c67995612fdf736/dbt/models/intermediate/int_recon__settlement_matching.sql): unmatched lines and duplicate classification.
- [Settlement engine](https://github.com/annastudios/settlement-engine/blob/f1c598e984fe013585074b5cf67c546eac91d847/settlement/reconciliation.py): accounting for repeat deliveries.
- [Olist warehouse](https://github.com/metin-b/olist-warehouse-performance-lab/blob/853a9fffefee7acdc568b7962d416aa2b7a2de5b/sql/04_indexes.sql): indexing against specific query patterns.
- [SQL performance lab](https://github.com/Jesster58/sql-performance-lab/blob/fec6211a5caa2d837cf865e66b402ae56575ebd6/benchmark.py) and [pgcompare](https://github.com/pg-tools/pgcompare/blob/f0c63c6b76045a409e611249b108a6a998a5e790/internal/pgcompare/bench.go): execution plan capture and repeated measurements.

This exercise combines those ideas in a separate schema and synthetic case. It is a point-in-time reconciliation lab, not a live payments system.
