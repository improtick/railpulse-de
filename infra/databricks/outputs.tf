output "warehouse_id" { value = databricks_sql_endpoint.dbt.id }
output "warehouse_http_path" { value = "/sql/1.0/warehouses/${databricks_sql_endpoint.dbt.id}" }
output "raw_volume_path" { value = "/Volumes/${databricks_catalog.raw.name}/${databricks_schema.landing.name}/${databricks_volume.raw.name}" }
output "catalogs" { value = [for c in databricks_catalog.env : c.name] }
output "cicd_application_id" { value = databricks_service_principal.cicd.application_id }
