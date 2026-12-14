# ADR-0002: Azure region

- Status: accepted · Date: 2026-12-14

## Context
GDPR baseline for German projects is an EU region (Germany West Central preferred). The Azure for Students subscription is restricted by policy to **Southeast Asia** only.

## Decision
Deploy all resources to `southeastasia`. Region is a single Terraform variable (`location`).

## Consequences
- No real personal data is processed: train and weather data are public open data; compensation claims are simulated. So no third-country transfer of personal data (GDPR Art. 44 ff.) takes place.
- In production this platform would run in `germanywestcentral`; switching is a one-variable change plus a rebuild.
- All services used (Databricks serverless, Event Hubs, PostgreSQL Flexible Server, ADLS, Key Vault, Functions) are available in Southeast Asia.
