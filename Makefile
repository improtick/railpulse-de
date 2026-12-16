# One command per task. Run `make help` to list them.
# .env is loaded and exported, so every command sees the same settings.
-include .env
export

.DEFAULT_GOAL := help
.PHONY: help setup format lint typecheck test check \
        infra-bootstrap infra-init infra-plan infra-apply infra-apply-azure infra-apply-dbx infra-destroy infra-fmt \
        secrets-push env-sync profile-fetch profile-report \
        function-build function-deploy function-run function-settings \
        claims-up claims-down claims-psql claims-simulate claims-extract \
        bundle-deploy stream-bronze stream-replay test-spark bronze-files bronze-reset \
        dbt-setup dbt-debug dbt-silver dbt-freshness dbt-full-refresh \
        dbt-gold dbt-build dbt-backfill dbt-elementary dbt-report dbt-show \
        airflow-env airflow-build airflow-start airflow-restart airflow-stop airflow-test \
        airflow-backfill dbt-ci dbt-ci-clean bundle-validate prod-deploy prod-bronze dbt-prod \
        dbt-governance gdpr-erase gdpr-retention gdpr-run

# CI/CD (ADR-0013): dbt-ci builds one sample day of dev bronze into rpde_dev.<DBT_CI_SCHEMA>_*;
# CI passes its own token, locally your az login gets a short-lived one (2ff814a6-... is the
# Azure Databricks app id). It is used as a plain bearer token (auth type pat).

DBT_CI_SCHEMA ?= ci_local
DATABRICKS_APP_ID := 2ff814a6-3304-4ab8-85cb-cd0e6f879c1d
CI_TOKEN = $${DBT_DATABRICKS_TOKEN:-$$(az account get-access-token --resource $(DATABRICKS_APP_ID) --query accessToken -o tsv)}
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
export TF_VAR_github_owner_id := $(GITHUB_OWNER_ID)
export TF_VAR_github_repo_id := $(GITHUB_REPO_ID)

# Claims database ("on-prem" Postgres in Docker) and the lake account the laptop jobs write to.
CLAIMS_COMPOSE := docker compose -f docker/claims/compose.yaml
HOURS ?= 6
export LAKE_ACCOUNT := rpde$(RPDE_ENV)lake$(RPDE_SUFFIX)

# Databricks CLI and Asset Bundles log in with your az login; the job needs the Event Hubs host.
EVENTHUB_FQDN := rpde-$(RPDE_ENV)-ehns-$(RPDE_SUFFIX).servicebus.windows.net
export DATABRICKS_AUTH_TYPE := azure-cli
export BUNDLE_VAR_eventhub_fqdn := $(EVENTHUB_FQDN)
export BUNDLE_VAR_alert_email := $(ALERT_EMAIL)

# dbt runs in its own environment (transform/pyproject.toml) and reads host + warehouse
# from .env; you log in through the browser once (OAuth), no token in any file.
DBT := uv run --project transform dbt
DBT_ARGS := --project-dir transform --profiles-dir transform

help:  ## Show available commands
	@grep -hE '^[a-zA-Z_-]+:.*?## ' Makefile | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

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

infra-apply-azure:  ## Build/refresh the Azure stack, then strip the provider's key-based settings
	$(TF_AZ) apply -var-file=envs/$(RPDE_ENV).tfvars
	$(MAKE) function-settings

infra-apply-dbx:  ## Build/refresh Unity Catalog on top of Azure
	$(TF_DBX) apply

infra-apply: infra-apply-azure infra-apply-dbx  ## Build everything

KV_NAME := rpde-$(RPDE_ENV)-kv-$(RPDE_SUFFIX)
RG_NAME := rpde-$(RPDE_ENV)-rg
FUNC_APP := rpde-$(RPDE_ENV)-ingest-$(RPDE_SUFFIX)
FUNC_BUILD := build/function

secrets-push:  ## Copy the DB API credentials from .env into Key Vault (silent: no secret echoed)
	@az keyvault secret set --vault-name $(KV_NAME) --name db-client-id --value "$(DB_CLIENT_ID)" -o none
	@az keyvault secret set --vault-name $(KV_NAME) --name db-api-key --value "$(DB_API_KEY)" -o none
	@echo "DB API secrets stored in $(KV_NAME)"

env-sync:  ## Write Databricks host + warehouse path from Terraform outputs into .env
	@sed -i '' "s|^DATABRICKS_HOST=.*|DATABRICKS_HOST=$$($(TF_AZ) output -raw databricks_workspace_url)|" .env
	@sed -i '' "s|^DATABRICKS_WAREHOUSE_HTTP_PATH=.*|DATABRICKS_WAREHOUSE_HTTP_PATH=$$($(TF_DBX) output -raw warehouse_http_path)|" .env
	@grep '^DATABRICKS_' .env

function-build:  ## Assemble the Function package in build/function (app + railpulse + pinned deps)
	rm -rf $(FUNC_BUILD)
	mkdir -p $(FUNC_BUILD)
	cp function_app/function_app.py function_app/host.json function_app/.funcignore $(FUNC_BUILD)/
	cp -R src/railpulse $(FUNC_BUILD)/railpulse
	uv export --no-dev --no-emit-project --no-hashes --format requirements.txt -o $(FUNC_BUILD)/requirements.txt

function-deploy: function-build  ## Publish the ingestion Function to Azure (remote build)
	cd $(FUNC_BUILD) && func azure functionapp publish $(FUNC_APP) --python

function-settings:  ## Remove the key-based storage settings the azurerm provider adds (issue #29993)
	az functionapp config appsettings delete -g $(RG_NAME) -n $(FUNC_APP) \
	  --setting-names AzureWebJobsStorage DEPLOYMENT_STORAGE_CONNECTION_STRING -o none
	@echo "Key-based storage settings removed from $(FUNC_APP); the host now uses its managed identity"

function-run:  ## Run one timer function now, e.g. make function-run FN=land_dwd
	@host=$$(az resource show -g $(RG_NAME) -n $(FUNC_APP) --resource-type Microsoft.Web/sites \
	  --query properties.defaultHostName -o tsv); \
	test -n "$$host" || { echo "No host name found for $(FUNC_APP)"; exit 1; }; \
	echo "Host: $$host"; \
	key=$$(az functionapp keys list -g $(RG_NAME) -n $(FUNC_APP) --query masterKey -o tsv); \
	curl -sS -o /dev/null -w "$(FN): HTTP %{http_code} (202 = started)\n" -X POST \
	  -H "x-functions-key: $$key" -H "Content-Type: application/json" -d '{}' \
	  "https://$$host/admin/functions/$(FN)"

claims-up:  ## Build and start the claims Postgres; waits until it is healthy
	$(CLAIMS_COMPOSE) up -d --build --wait

claims-down:  ## Stop the claims Postgres (data is kept in its Docker volume)
	$(CLAIMS_COMPOSE) down

claims-psql:  ## Open psql in the claims database as the owner
	$(CLAIMS_COMPOSE) exec db psql -U $${CLAIMS_DB_USER:-claims} -d $${CLAIMS_DB_NAME:-claims}

claims-simulate:  ## New claims from the last HOURS of landed arrivals, then move older claims along
	uv run python -m railpulse.claims simulate --hours $(HOURS)

claims-extract:  ## CDC: land new change-table rows in raw (high-water mark = last landed file)
	uv run python -m railpulse.claims extract

# GDPR (ADR-0014). Erasure starts on the laptop (claims database + raw files); the rpde-gdpr
# job then erases bronze, silver and gold in each catalog (daily, or now with gdpr-run).
gdpr-erase:  ## Right to erasure for one customer, e.g. make gdpr-erase CUSTOMER_ID=42
	@test -n "$(CUSTOMER_ID)" || { echo "Usage: make gdpr-erase CUSTOMER_ID=42"; exit 1; }
	uv run python -m railpulse.gdpr erase --customer-id $(CUSTOMER_ID)

gdpr-retention:  ## Erase customers with no activity for 3 years (Airflow runs it); DRY_RUN=1 only lists them
	uv run python -m railpulse.gdpr retention $(if $(DRY_RUN),--dry-run)

gdpr-run:  ## Carry out pending erasure requests in the RPDE_ENV catalog now, then purge and vacuum
	databricks bundle run -t $(RPDE_ENV) gdpr

bundle-deploy:  ## Build the wheel and deploy the Databricks jobs (dev target)
	databricks bundle deploy -t $(RPDE_ENV)

stream-bronze:  ## Run the bronze stream once: all new Event Hubs records, then stop
	databricks bundle run -t $(RPDE_ENV) bronze_train_events

stream-replay:  ## Rebuild bronze events, dead letters and windows from the raw Kafka table
	databricks bundle run -t $(RPDE_ENV) bronze_train_events \
	  --python-params "--catalog,rpde_$(RPDE_ENV),--fqdn,$(EVENTHUB_FQDN),--replay"

bronze-files:  ## Run the bronze job now: Auto Loader for all files, the stream, freshness check
	databricks bundle run -t $(RPDE_ENV) bronze_files

bronze-reset:  ## Forget one source's checkpoint + schema (only if its table has none of its rows)
	@test -n "$(SOURCE)" || { echo "Usage: make bronze-reset SOURCE=openboards_arrivals"; exit 1; }
	databricks fs rm -r dbfs:/Volumes/rpde_$(RPDE_ENV)/ops/checkpoints/files/$(SOURCE)

dbt-setup:  ## Install dbt in its own environment, plus its packages
	uv sync --project transform
	$(DBT) deps $(DBT_ARGS)

dbt-debug:  ## Check the dbt connection (the first run opens the browser to log in)
	$(DBT) debug $(DBT_ARGS)

dbt-silver:  ## Silver: unit tests, models and data tests, in dependency order
	$(DBT) build $(DBT_ARGS) --select staging silver

dbt-freshness:  ## Are the bronze sources fresh? Limits are in transform/models/staging/_sources.yml
	$(DBT) source freshness $(DBT_ARGS)

dbt-full-refresh:  ## Rebuild one incremental model from bronze, e.g. make dbt-full-refresh MODEL=stop_event
	@test -n "$(MODEL)" || { echo "Usage: make dbt-full-refresh MODEL=stop_event"; exit 1; }
	$(DBT) build $(DBT_ARGS) --select $(MODEL) --full-refresh

dbt-gold:  ## Gold: seeds, snapshot, star schema, metric views, with their tests
	$(DBT) build $(DBT_ARGS) --select resource_type:seed resource_type:snapshot intermediate gold semantic

dbt-build:  ## Everything in dependency order: staging, silver, gold, tests (the daily run)
	$(DBT) build $(DBT_ARGS)

dbt-backfill:  ## Reload past service days into gold, e.g. make dbt-backfill FROM=2026-10-01 TO=2026-10-07
	@test -n "$(FROM)" || { echo "Usage: make dbt-backfill FROM=2026-10-01 [TO=2026-10-07]"; exit 1; }
	$(DBT) build $(DBT_ARGS) --select fct_stop_event+ \
	  --vars '{backfill_from: "$(FROM)", backfill_to: "$(or $(TO),$(FROM))"}'

dbt-show:  ## Run one analysis and print its result, e.g. make dbt-show NAME=bad_day_streaks
	@test -n "$(NAME)" || { echo "Usage: make dbt-show NAME=bad_day_streaks [LIMIT=20]"; exit 1; }
	$(DBT) show $(DBT_ARGS) --select $(NAME) --limit $(or $(LIMIT),20)

dbt-elementary:  ## Create Elementary's tables once (test results, run history)
	$(DBT) run $(DBT_ARGS) --select elementary

dbt-governance:  ## Create the mask and row-filter functions and set the bronze policies (ADR-0014)
	$(DBT) run-operation apply_governance $(DBT_ARGS)

dbt-report:  ## Elementary data quality report (HTML in edr_target/, opens in the browser)
	uv run --project transform edr report --project-dir transform --profiles-dir transform \
	  --profile-target $(RPDE_ENV)

dbt-ci:  ## CI data check: sample day of bronze, full build in ci_* schemas (DBT_CI_SCHEMA=ci_local)
	@export DATABRICKS_AUTH_TYPE=pat DBT_CI_SCHEMA=$(DBT_CI_SCHEMA) DBT_DATABRICKS_TOKEN="$(CI_TOKEN)"; \
	  $(DBT) deps $(DBT_ARGS) && \
	  $(DBT) run-operation ci_sample $(DBT_ARGS) --target ci && \
	  $(DBT) build $(DBT_ARGS) --target ci

dbt-ci-clean:  ## Drop the rpde_dev.<DBT_CI_SCHEMA>_* schemas of a CI build
	@export DATABRICKS_AUTH_TYPE=pat DBT_CI_SCHEMA=$(DBT_CI_SCHEMA) DBT_DATABRICKS_TOKEN="$(CI_TOKEN)"; \
	  $(DBT) deps $(DBT_ARGS) && \
	  $(DBT) run-operation drop_ci_schemas $(DBT_ARGS) --target ci

bundle-validate:  ## Check the bundle for dev and prod without deploying (prod runs as rpde-cicd)
	databricks bundle validate -t dev
	BUNDLE_VAR_cicd_application_id=$${BUNDLE_VAR_cicd_application_id:-$$($(TF_DBX) output -raw cicd_application_id)} \
	  databricks bundle validate -t prod

# CD on merge to main (.github/workflows/cd.yml). Prod is a catalog on the shared
# infrastructure (ADR-0003), so these name the prod target directly and leave RPDE_ENV,
# which names the Azure resources, as it is. They run as rpde-cicd, not as you.
prod-deploy:  ## CD: deploy the bundle to the prod target (needs BUNDLE_VAR_cicd_application_id)
	databricks bundle deploy -t prod

prod-bronze:  ## CD: run the prod bronze job (all new raw files and events) and wait for it
	databricks bundle run -t prod bronze_files

dbt-prod:  ## CD: governance policies, then dbt build on rpde_prod: seeds, snapshot, models, tests
	@export DATABRICKS_AUTH_TYPE=pat DBT_DATABRICKS_TOKEN="$(CI_TOKEN)"; \
	  $(DBT) deps $(DBT_ARGS) && \
	  $(DBT) run-operation apply_governance $(DBT_ARGS) --target prod && \
	  $(DBT) build $(DBT_ARGS) --target prod

# Local Airflow (Astro CLI + Docker) in orchestration/. The image gets dbt, the railpulse
# code and the dbt project from the uv lock files; orchestration/.env holds its secrets.
AIRFLOW_BUILD := orchestration/include/build

airflow-env:  ## Write orchestration/.env: Databricks token, Slack, claims DB, 6-day raw SAS, bronze job id
	uv run python -m railpulse.orchestration.env_file

airflow-build:  ## Prepare the Airflow image inputs: locked requirements, railpulse wheel, dbt project
	rm -rf $(AIRFLOW_BUILD) && mkdir -p $(AIRFLOW_BUILD)/transform
	uv export --frozen --no-dev --no-emit-project --format requirements.txt -q \
	  -o $(AIRFLOW_BUILD)/railpulse-requirements.txt
	uv export --project transform --frozen --no-emit-project --format requirements.txt -q \
	  -o $(AIRFLOW_BUILD)/dbt-requirements.txt
	uv build --wheel -q -o $(AIRFLOW_BUILD)
	cp -R transform/analyses transform/macros transform/models transform/seeds transform/snapshots \
	  transform/tests transform/dbt_project.yml transform/packages.yml transform/package-lock.yml \
	  $(AIRFLOW_BUILD)/transform/
	@ls $(AIRFLOW_BUILD)

airflow-start: airflow-build  ## Build the image and start Airflow (UI http://localhost:8080)
	cd orchestration && astro dev start

airflow-restart: airflow-build  ## Rebuild and restart after a change to dbt models or railpulse code
	cd orchestration && astro dev restart

airflow-stop:  ## Stop Airflow (its metadata database is kept)
	cd orchestration && astro dev stop

airflow-test: airflow-build  ## DAG integrity and unit tests inside the Airflow image
	cd orchestration && astro dev pytest

airflow-backfill:  ## Rebuild past service days in gold, e.g. make airflow-backfill FROM=2026-12-10 TO=2026-12-12
	@test -n "$(FROM)" || { echo "Usage: make airflow-backfill FROM=2026-12-10 [TO=2026-12-12]"; exit 1; }
	@# docker exec, not astro dev run: it shows Airflow's error messages. The prep step works
	@# around an Airflow 3.3.2 deadline bug (see orchestration/include/rpde/backfill_prep.py).
	@sched="$$(docker ps -qf name=scheduler)"; test -n "$$sched" || { echo "Airflow is not running: make airflow-start"; exit 1; }; \
	docker exec "$$sched" python -m include.rpde.backfill_prep rpde_daily && \
	docker exec "$$sched" airflow backfill create --dag-id rpde_daily \
	  --from-date $(FROM) --to-date $(or $(TO),$(FROM))T23:59:59 \
	  --reprocess-behavior completed --max-active-runs 1

test-spark:  ## Spark tests on a local Spark (needs Java; CI runs them too)
	uv run --group spark pytest tests/spark

infra-destroy:  ## Tear everything down (Unity Catalog first, then Azure)
	$(TF_DBX) destroy
	$(TF_AZ) destroy -var-file=envs/$(RPDE_ENV).tfvars
