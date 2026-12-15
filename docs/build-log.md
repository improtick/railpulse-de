# Build log

Every error, fix and changed decision. Feeds the runbook and quick-fix table.

| Date | Problem / change | Cause | Fix |
| --- | --- | --- | --- |
| 2026-12-14 | brew: "Refusing to load formula … from untrusted tap" | Homebrew 6 tap trust | `brew trust --formula <tap>/<formula>`, install by full name |
| 2026-12-14 | Power BI not usable with school account | Tenant licensing | Switched BI to Databricks AI/BI dashboard |
| 2026-12-14 | Only `southeastasia` allowed | Azure for Students region policy | ADR-0002 |
| 2026-12-15 | AccountNameInvalid "rpdetfstate" + placeholder | placeholder left in .env | generate suffix with tr/urandom; bootstrap script validates it |
| 2026-12-15 | terraform: "An argument named … is not expected here" | module variables.tf missing/empty | recreate file; check every module folder before init |
| 2026-12-15 | subscription ID "not known by Azure CLI" | placeholder in .env | fill from `az account show --query id` |
| 2026-12-15 | "Invalid for_each argument … known only after apply" | map key depended on an apply-time value | static keys + bool flag filter |
| 2026-12-15 | terraform asks for var.alert_email / var.my_ip | ran terraform directly, .env not loaded | always use make targets |
| 2026-12-15 | Budget 400 "invalid email addresses" | placeholder in .env | set ALERT_EMAIL |
| 2026-12-15 | Postgres SkuNotAvailable (B1ms, B2s) | Azure for Students blocks Burstable PG in southeastasia | postgres_enabled=false; claims DB in Docker (ADR-0003) |
| 2026-12-15 | tfvars "Missing newline after argument" | echo appended to a line without newline | edit the file directly |
- 2026-12-15 seg-03: DB Timetables API answered 401 "Cannot find valid subscription" → DB replaced it with OpenBoards; client rewritten, app subscribed to OpenBoards.
- 2026-12-15 seg-03: DB Open Data portal no longer lists Haltestellendaten → official 2020 CSV from a GitHub mirror.
- 2026-12-15 seg-03: `source .env` failed on a `<placeholder>` → `.env.example` uses empty values.
- 2026-12-15 seg-03: OpenBoards truncates at 50 entries per transport type in a 3 h window → ingestion will use 30 min windows.
