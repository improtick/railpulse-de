#!/usr/bin/env bash
# One-time: create the remote-state storage that Terraform itself cannot create
# (chicken-and-egg). Re-running is safe: every az command is idempotent.
set -euo pipefail

: "${AZURE_LOCATION:?set in .env}"
[[ "${RPDE_SUFFIX:-}" =~ ^[a-z0-9]{4}$ ]] || { echo "RPDE_SUFFIX in .env must be 4 lowercase letters/digits"; exit 1; }

RG="rpde-tfstate-rg"
SA="rpdetfstate${RPDE_SUFFIX}"
ME="$(az ad signed-in-user show --query id -o tsv)"
SUB="$(az account show --query id -o tsv)"

az group create -n "$RG" -l "$AZURE_LOCATION" \
  --tags project=railpulse-de owner=shahariar purpose=tfstate -o none
az storage account create -n "$SA" -g "$RG" -l "$AZURE_LOCATION" \
  --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 \
  --allow-blob-public-access false --allow-shared-key-access false -o none
# state is read with Entra ID, not account keys
az role assignment create --assignee "$ME" --role "Storage Blob Data Contributor" \
  --scope "/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.Storage/storageAccounts/$SA" -o none || true
sleep 30  # role assignments need a moment to propagate
az storage container create -n tfstate --account-name "$SA" --auth-mode login -o none

for stack in azure databricks; do
  mkdir -p "infra/${stack}"
  cat > "infra/${stack}/backend.hcl" <<HCL
resource_group_name  = "${RG}"
storage_account_name = "${SA}"
container_name       = "tfstate"
key                  = "${stack}.tfstate"
use_azuread_auth     = true
HCL
done
echo "Remote state ready in ${SA}/tfstate"
