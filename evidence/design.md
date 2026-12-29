# How LedgerLens closes a day

```mermaid
flowchart LR
    L[Ledger entries] --> N[Net captures and refunds]
    B[Bank deliveries] --> D[Group by event ID and payload]
    D --> C[Flag conflicts and sum unique events]
    N --> J[Full join by payment]
    C --> J
    J --> R[Review queue]
    J --> S[Read-only daily counts]
```

### Data model

```mermaid
erDiagram
    LEDGER {
        bigint entry_id PK
        int merchant
        text payment
        text kind
        bigint paise
        timestamptz recorded_at
    }
    BANK {
        bigint delivery_id PK
        int merchant
        text payment
        text event_id
        bigint signed_paise
        timestamptz received_at
    }
    PAYMENT_KEY ||--o{ LEDGER : identifies
    PAYMENT_KEY ||--o{ BANK : identifies
    PAYMENT_KEY {
        int merchant
        text payment
    }
```

`PAYMENT_KEY` is a logical grouping, not a third table. A foreign key between the feeds would reject the bank-only cases the audit is supposed to find. The audit restricts both inputs to a single merchant before matching payment IDs.

### Review procedure

![Payment differences at the reporting cutoff](case.png)

1. Open [review.csv](../results/review.csv). Amounts are in paise. A and B offset each other, as do D and X. Do not clear the queue because the net is zero.
2. Check E's duplicate count before opening a financial exception. Its second delivery changed no money.
3. Move the cutoff forward one minute. D has arrived and X reverses; do not overwrite the prior close.
4. If a bank ID maps to different payloads, hold the affected payments for review. The runner injects a conflict and rolls it back. A null delta cannot certify a balanced close.

### Plan review

Compare [before](../results/before.json) with [after](../results/after.json). The same query returned 508 rows in both phases, checked field by field. The two scans changed from sequential to index-only with zero heap fetches in the saved indexed plan. The price is 56.1 MiB of extra indexes. Test a wider merchant range and a write-heavy workload before recommending these indexes elsewhere.
