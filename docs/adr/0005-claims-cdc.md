# ADR-0005: Claims database and change data capture

Status: accepted · 2026-12-15

## Context

The compensation KPI needs the claims back office, an operational Postgres database that
German companies would run on-prem. Rows are inserted, updated (status lifecycle, a new
IBAN) and deleted (withdrawn claims). The lake must see every change, in order, exactly
once, without the extract ever reading personal data it does not need.

## Decision

- **Postgres 18.7 in Docker on the laptop** (own Dockerfile with the schema baked in);
  Azure PostgreSQL is blocked for the student offer in southeastasia (ADR-0003).
  18.x rather than 19.0: a year of patch releases matters more than new features here.
- **Claims are simulated from real delays:** the simulator reads the OpenBoards arrivals
  already in raw, so every claim points at a real journey and silver can check the
  reported delay against the observed one.
- **Trigger-based change table** (`claims.change_log`): one row per insert, update or
  delete, with the full new row (old row for deletes), `changed_at` and the transaction id.
- **High-water mark = highest `change_id` already landed**, read from the file names in
  raw. No separate state file can drift from what is really there.
- **Out-of-order commits:** identity values are handed out at insert time but become
  visible at commit time, so id 41 can appear after id 42 was read. The extract takes a
  short `SHARE` lock on the change table (waits for in-flight writers, blocks new ones for
  milliseconds), reads `max(change_id)` as a safe upper bound and releases the lock.
  A test commits id 1 after id 2 and proves nothing is skipped.
- **Least privilege:** the extract logs in as `cdc_reader`: `SELECT` and `MAINTAIN` (for
  the lock) on `change_log` only. It cannot read `customer` directly.
- **Landing:** `raw/landing/claims/changes/date=…/changes_{first}_{last}.jsonl`, at most
  50,000 changes per file. Ranges never overlap, so re-runs cannot duplicate. A run
  manifest goes to `raw/landing/_runs/claims_cdc/`.
- **Identity:** the laptop job writes as the signed-in admin (`az login`, Storage Blob Data
  Contributor on the lake via Terraform); no storage keys.

## Alternatives

- **Logical replication with Debezium / Kafka Connect:** reads the WAL in commit order,
  needs no triggers and adds no write cost. It is the production choice for many tables
  and high volume. Here it would add a Kafka Connect cluster for three small tables.
- **`updated_at` high-water mark:** misses deletes and suffers the same commit-order gap;
  fine only for append-mostly tables without deletes.
- **Azure Data Factory with a self-hosted integration runtime:** the usual managed way to
  copy on-prem databases; it would need a Windows VM or service on the laptop.
