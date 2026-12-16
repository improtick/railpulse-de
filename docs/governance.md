# Governance and GDPR

Who may see what, how personal data is protected, and how a person is erased.
Decisions: [ADR-0014](adr/0014-governance.md). Pseudonymisation: [ADR-0009](adr/0009-silver-dbt.md).
Column descriptions (the data dictionary) are in the dbt docs; German terms in the
[glossary](glossary.md).

## Ownership and access per layer

| Layer | Holds | Owner (writes) | Who reads |
| --- | --- | --- | --- |
| Raw (`rpde_raw.landing.raw`) | Source files as received, incl. personal data | Ingestion (Function, laptop jobs) | Pipelines, `rpde_claims_restricted` |
| Bronze | Source rows + lineage; customer rows masked | Databricks jobs | `rpde_engineers` (personal values only if also in `rpde_claims_restricted`) |
| Silver | 3NF, personal data only as salted hashes | dbt | `rpde_engineers` |
| Gold | Star schema and metric views; customer hashes masked | dbt | `rpde_engineers`, `rpde_analysts` (prod only) |
| Ops | Run metadata, erasure log | Jobs, dbt | `rpde_engineers` |

Data owner of the claims data: the customer service lead (business). Technical owner of
the platform: data engineering. Group membership is reviewed when someone joins, changes
role or leaves.

## Record of processing activities (Verzeichnis von Verarbeitungstätigkeiten, Art. 30)

| Field | Entry |
| --- | --- |
| Name | Analysis of train delays and passenger compensation claims (RailPulse DE) |
| Controller | The rail company's customer service (in this project: simulated) |
| Purposes | Plan staff for compensation claims; estimate EUR exposure; check reported against observed delays |
| Categories of data subjects | Passengers who submitted a compensation claim |
| Categories of personal data | Name, e-mail, IBAN, postcode; ticket and claim data linked to them |
| Legal basis | Art. 6(1)(b) (handling the claim, contract) and 6(1)(f) (aggregate analysis, legitimate interest); analysis uses pseudonymised data |
| Recipients | Internal only: data engineering, analysts (pseudonymised, masked) |
| Third-country transfer | None with real personal data: the claims are simulated. Region note in ADR-0002 |
| Erasure periods | See the Löschkonzept below |
| Technical and organisational measures | See TOMs below |

## Technical and organisational measures (TOMs, Art. 32)

| Goal | Measure |
| --- | --- |
| Pseudonymisation | Salted SHA-256 from silver on; salt in a Databricks secret scope, never in code (ADR-0009) |
| Confidentiality: access control | Account groups and Unity Catalog grants as Terraform; column masks and a row filter on personal data; analysts read prod gold only |
| Confidentiality: identities | Managed identities and OIDC, no personal tokens in CI; storage account keys disabled; least privilege for the CI/CD identity (ADR-0013) |
| Encryption | At rest: Azure Storage and Delta (platform-managed keys). In transit: TLS only (`abfss`, HTTPS, Kafka over TLS) |
| Integrity | Changes only through pull requests with required checks; prod changed only by CD; data tests on every layer |
| Availability and resilience | Raw layer kept unchanged for replay; Delta time travel for 7 days; retries and alerts |
| Data minimisation | Gold gets no e-mail hash and no source id; postcode reduced to 2 digits |
| Erasure and retention | Erasure job and retention rules in code (below) |
| Accountability | `ops.erasure_log`, Unity Catalog audit logs, this document, ADRs |
| Regular review | Access review per role change; new personal-data columns need a policy (checklist below) |

## Retention and deletion (Löschkonzept)

| Data | Where | Kept | Deleted by |
| --- | --- | --- | --- |
| Customer identity (name, e-mail, IBAN, postcode) | Claims DB, raw, bronze, silver, gold | Until erasure request, or 3 years without activity and no open claim (§195 BGB) | `make gdpr-erase`, Airflow `claims_retention`, then job `rpde-gdpr` |
| Tickets and claims of an erased customer | All layers | Kept, anonymous | — |
| Quarantine rows | `bronze.quarantine` | 30 days | Job `rpde-gdpr` |
| Old file versions (time travel) | Delta tables | 7 days | `VACUUM` in job `rpde-gdpr` |
| Delta commit logs | Delta tables | 30 days | Delta log clean-up |
| Erasure requests and log | Raw `gdpr/requests`, `ops.erasure_log` | Proof of erasure, no personal data | — |
| Train, station and weather data | All layers | No personal data; for the project's life | `make infra-destroy` |

In a real company, payout bookings are also kept in accounting for 10 years (§257 HGB,
§147 AO). That is the accounting system's job; this analytics platform needs no identity
for it.

## Runbook: erase one customer

1. Find the internal id (claims database or `silver.customer`, as a member of
   `rpde_claims_restricted`).
2. `make claims-up` if the database is stopped, then `make gdpr-erase CUSTOMER_ID=<id>`.
   It anonymises the source, lands the anonymised row, scrubs raw and writes the request.
3. Dev: `make gdpr-run`, or wait for the daily run at 19:30 UTC. Prod: the daily run.
4. Proof: `SELECT * FROM rpde_<env>.ops.erasure_log` shows the request with rows per table.
5. After 7 days the old file versions are gone (VACUUM); the answer to the person can say
   "erased" as soon as step 4 shows the request in both catalogs.

## Checklist: a new column or table with personal data
- Pseudonymise it in silver, or keep it in bronze only.
- Add a mask or filter in `transform/macros/governance.sql` and the table to
  `PII_TABLES` in `src/railpulse/gdpr/lakehouse.py`.
- Extend the record of processing and the Löschkonzept above.

## Known limits
- Delta commit logs keep file statistics for 30 days; they can hold hashes of an erased
  person until then.
- Elementary test results can contain sample values of failed tests; they hold hashes
  only, never raw personal data, because tests run on silver and gold.
- The laptop's claims database has no backups. A real system would need erasure in
  backups too (or crypto-shredding, ADR-0014).
