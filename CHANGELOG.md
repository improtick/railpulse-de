# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com) and [Conventional Commits](https://www.conventionalcommits.org).

## [Unreleased]
### Added
- Repo foundation: uv project, ruff, mypy, pytest, pre-commit with gitleaks, CI, PR template.
- `railpulse.common.timeutil`: UTC storage and Berlin service-day rules with DST tests.
- Requirements, ADR-0001 (stack), ADR-0002 (region), build log.
- Terraform: remote state bootstrap, Azure stack (ADLS, Key Vault, Event Hubs + schema group, Function App, monitoring, Databricks workspace, budget alerts) and Unity Catalog stack (catalogs, schemas, volumes, SQL warehouse).
- ADR-0003: environments as catalogs, two Terraform stacks, claims DB on-prem in Docker.

## [0.3.0] - 2026-12-15
### Added
- Typed source clients: DB OpenBoards (rate-limited, retries), DB station CSV, DWD hourly zips.
- Profiling CLI (`make profile-fetch`, `make profile-report`) and `docs/profiling/profile-report.md`.
- Source catalogue `docs/sources.md` with licences, quirks and revision behaviour.
### Changed
- DB source: Timetables API → OpenBoards API (DB replaced the product).
- `.env.example` uses empty values instead of placeholders.
