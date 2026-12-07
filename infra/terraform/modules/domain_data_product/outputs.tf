# Outputs = the module's "return values". The caller reads them as module.<name>.<output>.

output "raw_dataset_id" {
  description = "Dataset id of the domain's raw zone."
  value       = google_bigquery_dataset.this["raw"].dataset_id
}

output "products_dataset_id" {
  description = "Dataset id of the domain's published data product."
  value       = google_bigquery_dataset.this["products"].dataset_id
}

output "pipeline_service_account_email" {
  description = "Email of the service account the domain pipeline runs as."
  value       = google_service_account.pipeline.email
}
