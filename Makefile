# One command per task. Run `make help` to list them.
# .env is loaded and exported, so every command sees the same settings.
-include .env
export

.DEFAULT_GOAL := help
.PHONY: help setup format lint typecheck test check \
        infra-bootstrap infra-init infra-plan infra-apply infra-destroy infra-fmt infra-apply-azure infra-apply-dbx secrets-push env-sync secrets-push env-sync to secrets-push env-sync profile-fetch profile-report

RPDE_ENV ?= dev
MY_IP ?= $(shell curl -s https://api.ipify.org)
TF_AZ  := terraform -chdir=infra/azure
TF_DBX := terraform -chdir=infra/databricks

# Personal values reach Terraform as TF_VAR_* from .env, never from committed files.
export TF_VAR_subscription_id := $(AZURE_SUBSCRIPTION_ID)
export TF_VAR_suffix := $(RPDE_SUFFIX)
export TF_VAR_alert_email := $(ALERT_EMAIL)
export TF_VAR_my_ip := $(MY_IP)
export TF_VAR_state_storage_account := rpdetfstate$(RPDE_SUFFIX)

help:  ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

setup:  ## Install Python deps and git hooks
	uv sync
	uv run pre-commit install --install-hooks

format:  ## Auto-format and auto-fix code
	uv run ruff format .
	uv run ruff check --fix .
	terraform fmt -recursive infra

lint:  ## Lint without changing files
	uv run ruff format --check .
	uv run ruff check .

typecheck:  ## Static type check
	uv run mypy

test:  ## Run unit tests
	uv run pytest

check: lint typecheck test  ## Everything CI runs
	uv run pre-commit run --all-files

profile-fetch:  ## Pull live samples (DB API, DWD) into data/samples/
	uv run python -m railpulse.profiling fetch

profile-report:  ## Profile all samples into docs/profiling/profile-report.md
	uv run python -m railpulse.profiling report

infra-bootstrap:  ## One-time: create remote-state storage
	./scripts/bootstrap_tfstate.sh

infra-init:  ## terraform init for both stacks
	$(TF_AZ) init -backend-config=backend.hcl
	$(TF_DBX) init -backend-config=backend.hcl

infra-fmt:  ## Check Terraform formatting and validate both stacks
	terraform fmt -check -recursive infra
	$(TF_AZ) validate
	$(TF_DBX) validate

infra-plan:  ## Show what would change in Azure
	$(TF_AZ) plan -var-file=envs/$(RPDE_ENV).tfvars

infra-apply-azure:  ## Build/refresh the Azure stack
	$(TF_AZ) apply -var-file=envs/$(RPDE_ENV).tfvars

infra-apply-dbx:  ## Build/refresh Unity Catalog on top of Azure
	$(TF_DBX) apply

infra-apply: infra-apply-azure infra-apply-dbx  ## Build everything

KV_NAME := rpde-$(RPDE_ENV)-kv-$(RPDE_SUFFIX)

secrets-push:  ## Copy the DB API credentials from .env into Key Vault (silent: no secret echoed)
	@az keyvault secret set --vault-name $(KV_NAME) --name db-client-id --value "$(DB_CLIENT_ID)" -o none
	@az keyvault secret set --vault-name $(KV_NAME) --name db-api-key --value "$(DB_API_KEY)" -o none
	@echo "DB API secrets stored in $(KV_NAME)"

env-sync:  ## Write Databricks host + warehouse path from Terraform outputs into .env
	@sed -i '' "s|^DATABRICKS_HOST=.*|DATABRICKS_HOST=$$($(TF_AZ) output -raw databricks_workspace_url)|" .env
	@sed -i '' "s|^DATABRICKS_WAREHOUSE_HTTP_PATH=.*|DATABRICKS_WAREHOUSE_HTTP_PATH=$$($(TF_DBX) output -raw warehouse_http_path)|" .env
	@grep '^DATABRICKS_' .env

infra-destroy:  ## Tear everything down (Unity Catalog first, then Azure)
	$(TF_DBX) destroy
	$(TF_AZ) destroy -var-file=envs/$(RPDE_ENV).tfvars
