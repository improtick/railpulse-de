variable "name" { type = string }
variable "resource_group" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }
variable "github_repository" { type = string } # OWNER/NAME
variable "github_owner_id" { type = string }
variable "github_repo_id" { type = string }
