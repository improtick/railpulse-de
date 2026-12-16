# ADR-0014: Access roles, masks on personal data, and erasure end to end

Status: accepted · 2026-12-17 (Unity Catalog row filters and column masks, Delta GDPR
guidance, dbt-databricks 1.13.1 and Databricks account groups checked the same day)

## Context

The claims source holds personal data: name, e-mail, IBAN and postcode. Silver and gold
only hold salted hashes (ADR-0009). Bronze and the raw files still hold the source values,
because the raw layer must stay replayable. The requirements say gold is for analysts and
personal data is only for `rpde_claims_restricted`. GDPR adds the right to erasure
(Art. 17, answered within one month, Art. 12(3)), storage limitation (Art. 5(1)(e)) and
accountability (Art. 5(2)). Before this segment only the owner of a table could read it,
so the user could not read prod, which the CI/CD identity owns.

## Decision

### Roles: account groups, grants in Terraform
| Group | Kind | Gets |
| --- | --- | --- |
| `rpde_engineers` | Role | Read and EXECUTE on every schema of `rpde_dev` and `rpde_prod` |
| `rpde_analysts` | Role | Read on `rpde_prod.gold` only (star schema and metric views) |
| `rpde_claims_restricted` | Attribute | No table by itself. Masks and filters show personal data only to members. Read on the raw volume, which cannot be masked |

- These are **account groups**. Unity Catalog grants and `is_account_group_member()` only
  work with account groups, not workspace-local ones. They were created once in the
  workspace UI. The grants are Terraform (`infra/databricks/access.tf`), so access is
  reviewed in pull requests.
- Writes stay with the jobs and CD. No person gets MODIFY on prod.
- The pipeline identities (the user in dev, `rpde-cicd` in prod) are members of
  `rpde_claims_restricted`, because they must read real values to hash them.

### Masks and a row filter, set in one place
`make dbt-governance` (macro `apply_governance`) creates 3 SQL functions in
`<catalog>.governance` and sets 4 policies. CD runs it before every prod build.
| Table | Policy | A non-member sees |
| --- | --- | --- |
| `bronze.claims_changes.row_data` | `mask_claims_row` (customer rows only) | `{"customer_id": 42, "masked": true}` |
| `bronze.quarantine` | row filter `filter_quarantine` | no quarantined claims rows |
| `gold.dim_customer.customer_hash`, `iban_hash` | `mask_pii` | `***` |

- **Why one macro and not dbt's `column_mask` config.** dbt-databricks applies that config
  only with `use_materialization_v2`. The default table materialization ignores it without
  a warning; the first try showed this. Bronze tables are written by Auto Loader, not dbt,
  so a macro is needed anyway. Unity Catalog keeps a mask when dbt replaces a table, as
  long as the column keeps its name.
- **Guard:** `not_null` on `silver.customer.email_hash` and `iban_hash`. A run as a
  non-member would read masked JSON and produce null hashes, and the test stops it.
- `postcode_area` (2 digits) stays visible: analysts need the region, and it does not
  identify a person on its own.

### Right to erasure: anonymise the source, delete everywhere else
1. **Source (claims database):** the customer row is anonymised, not deleted. A delete
   would cascade to tickets and claims, which the backlog and payout figures need, and
   which say nothing about a person once the customer is anonymous. The older change rows
   of the customer are deleted from `change_log`.
2. **Raw:** the landed CDC files are rewritten without those rows. Auto Loader does not
   reload a changed file, and a replay from raw now rebuilds bronze without the person.
3. **Request file** `landing/gdpr/requests/<time>_<id>.json` with the internal customer id
   only. It tells every catalog what to do. Dev and prod each carry it out once and record
   it in `ops.erasure_log` (no customer id in the log).
4. **Job `rpde-gdpr`** (daily 19:30 UTC, after the stream): DELETE from gold, the snapshot,
   silver, bronze (rows older than the anonymised one) and the quarantine, then
   `REORG TABLE ... APPLY (PURGE)` (with deletion vectors a DELETE only marks rows) and
   `VACUUM`. Erasure is logical within a day and physical after the 7-day VACUUM
   retention, so within 8 days and well inside the one month of Art. 12(3).
5. The next dbt run rebuilds silver and gold from the anonymised row, so the person's
   claims still count, without the person.

### Retention in code
- Customers with no activity for 3 years and no open claim are erased by the same path
  (`claims_retention` task in `rpde_ingest`, `make gdpr-retention`). 3 years is the
  regular limitation period for claims (§195 BGB). The code counts 3 × 365 days from the
  last activity; the law counts from the end of the year, so the code is slightly stricter.
- Quarantine rows older than 30 days are deleted: their payload can hold raw source data.

## Alternatives

| Option | Why not here |
| --- | --- |
| ABAC policies on governed tags (catalog-wide masks by tag) | Scales to hundreds of tables and many teams; here 4 policies on 3 tables are clearer as code. Move to ABAC when tables with personal data multiply |
| Crypto-shredding (encrypt per person, delete the key) | Erases everywhere at once, also in backups; needs key management per person. Worth it when copies cannot be found and deleted |
| Delete the customer in the source | Cascades to tickets and claims and breaks the business figures |
| Workspace-local groups | Cannot be used in Unity Catalog grants |
| dbt `column_mask` config with `use_materialization_v2` | Changes how every table is built; one macro covers bronze too |

## Consequences
- A new table with personal data needs a line in `apply_governance` and in
  `lakehouse.PII_TABLES`; the review checklist in `docs/governance.md` says so.
- People outside `rpde_claims_restricted` cannot run dbt: the guard tests stop them.
- Delta keeps commit logs for 30 days. They hold file statistics (min and max values),
  which can include hashes of an erased person until the log expires.
