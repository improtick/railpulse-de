# ADR-0003: Environments, Terraform stacks and the claims database

- Status: accepted · Date: 2026-12-15

## Context
One student subscription, one region, 100 USD credit, a 3–5 day build. A second full Azure environment would double cost without teaching anything new. Azure for Students also blocks every Burstable PostgreSQL SKU in southeastasia (B1ms and B2s returned `SkuNotAvailable`).

## Decision
1. **Environments are separated in Unity Catalog, not in Azure.** Shared Azure infrastructure; catalogs `rpde_dev` and `rpde_prod` (schemas bronze, silver, gold, ops). Raw data lives once, in `rpde_raw.landing.raw`, and both environments read it.
2. **Two Terraform stacks with remote state:** `infra/azure` (resources) and `infra/databricks` (Unity Catalog). The Databricks provider can only log in after the workspace exists, so the second stack reads the first one's outputs via `terraform_remote_state`.
3. **The claims database runs in Docker next to Airflow** and plays an on-prem OLTP source; Airflow extracts its changes to the raw zone. The Azure PostgreSQL module stays in code behind `postgres_enabled` (default `false`).

## Consequences
- dev and prod share compute and storage accounts; isolation is by catalog permissions. In a company, prod would get its own subscription and workspace — the same modules with a second `envs/prod.tfvars`.
- On-prem → cloud CDC mirrors the most common German setup (SAP/Oracle/Postgres on-prem, lakehouse in the cloud).
- Rebuild = `make infra-bootstrap && make infra-init && make infra-apply`; teardown = `make infra-destroy`.
