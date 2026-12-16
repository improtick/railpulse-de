# Non-secret, non-personal config for dev. Personal values (subscription, email, IP,
# suffix) come from .env as TF_VAR_* so they never land in the public repo.
location          = "southeastasia"
env               = "dev"
owner             = "shahariar"
budget_amount_usd = 100
budget_start_date = "2026-12-01T00:00:00Z"
eventhubs_enabled = true
postgres_sku      = "B_Standard_B2s"
postgres_enabled  = false
github_repository = "improtick/railpulse-de"
