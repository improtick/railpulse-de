# Identity for GitHub Actions: no secret exists anywhere. GitHub issues a short-lived OIDC
# token per job; Entra trusts it only for the exact subjects below (this repository, and
# either a pull request or the protected "prod" environment) and returns an access token.
locals {
  # Repositories created since 15 July 2026 get immutable subjects with numeric ids:
  # repo:OWNER@OWNER_ID/NAME@REPO_ID:<context>, so a renamed or re-created repo cannot match.
  owner   = split("/", var.github_repository)[0]
  repo    = split("/", var.github_repository)[1]
  subject = "repo:${local.owner}@${var.github_owner_id}/${local.repo}@${var.github_repo_id}"
  subjects = {
    pull-request = "${local.subject}:pull_request"
    prod         = "${local.subject}:environment:prod"
  }
}

resource "azurerm_user_assigned_identity" "cicd" {
  name                = var.name
  resource_group_name = var.resource_group
  location            = var.location
  tags                = var.tags
}

resource "azurerm_federated_identity_credential" "github" {
  for_each                  = local.subjects
  name                      = "github-${each.key}"
  user_assigned_identity_id = azurerm_user_assigned_identity.cicd.id
  issuer                    = "https://token.actions.githubusercontent.com"
  audience                  = ["api://AzureADTokenExchange"]
  subject                   = each.value
}
