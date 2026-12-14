# Build log

Every error, fix and changed decision. Feeds the runbook and quick-fix table.

| Date | Problem / change | Cause | Fix |
| --- | --- | --- | --- |
| 2026-12-14 | brew: "Refusing to load formula … from untrusted tap" | Homebrew 6 tap trust | `brew trust --formula <tap>/<formula>`, install by full name |
| 2026-12-14 | Power BI not usable with school account | Tenant licensing | Switched BI to Databricks AI/BI dashboard |
| 2026-12-14 | Only `southeastasia` allowed | Azure for Students region policy | ADR-0002 |
