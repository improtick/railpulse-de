# CI/CD runbook

How code reaches prod: ADR-0013. Pull request → five checks → squash merge → `cd` deploys
prod as `rpde-cicd`. Terraform changes are applied by hand with `make infra-apply`.

```mermaid
flowchart LR
  PR[Pull request] --> CI{ci: 5 checks}
  CI -->|green| M[Squash merge to main]
  M --> CD[cd: bundle deploy prod]
  CD --> B[prod bronze job]
  B --> D[dbt build prod]
  M --> C[dbt-ci-cleanup drops ci_pr_n_*]
```

## Settings this depends on

| Where | What |
| --- | --- |
| GitHub variables | `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` (Terraform outputs), `DATABRICKS_HOST`, `DATABRICKS_WAREHOUSE_HTTP_PATH` |
| GitHub secrets | `ALERT_EMAIL`, `RPDE_SUFFIX` |
| GitHub environment `prod` | deployment branch `main` only |
| Ruleset on `main` | PR required; `python-quality`, `spark-tests`, `airflow-dags`, `terraform`, `dbt-ci` required |
| Azure | identity `rpde-dev-cicd-id` with federated credentials for `pull_request` and `environment:prod` |

## Runbook

| Situation | Do this |
| --- | --- |
| Refresh prod without a code change | Actions → cd → Run workflow (branch `main`) |
| `cd` failed in `prod-bronze` | Open the `Run URL` in the step log; the task output shows `FAILED` with the reason. `UNKNOWN_FIELD_EXCEPTION` (new JSON field): Re-run failed jobs, the schema is already updated |
| `cd` or `dbt-ci` fails at `azure/login` | Check the four variables; the federated subjects must match the repo and owner ids (`make infra-plan`) |
| `dbt-ci` fails in a test | It is a real failure on the sample day: download the `dbt-ci-target` artifact (`run_results.json`) or reproduce with `make dbt-ci`, then `make dbt-ci-clean` |
| Leftover `ci_pr_*` schemas (cleanup cancelled) | `make dbt-ci-clean DBT_CI_SCHEMA=ci_pr_<n>` |
| Main shows cancelled checks | Only a newer run of the same pull request may cancel; anything else is a bug in the concurrency group |
| Read prod tables as a person | Not yet: prod belongs to `rpde-cicd`; read roles come with governance (Segment 14) |
| Dependabot pull request | Data jobs are skipped (no OIDC token); for dbt or adapter bumps run `make dbt-ci` locally before merging |
| Change Terraform | PR shows fmt/validate only; after merge run `make infra-init` (new modules) and `make infra-apply` |
