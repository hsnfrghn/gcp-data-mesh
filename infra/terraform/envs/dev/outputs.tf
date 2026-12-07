output "landing_bucket" {
  value = google_storage_bucket.landing.name
}

output "orders_products_dataset" {
  value = module.orders.products_dataset_id
}

output "inventory_products_dataset" {
  value = module.inventory.products_dataset_id
}

output "pipeline_service_accounts" {
  value = {
    orders    = module.orders.pipeline_service_account_email
    inventory = module.inventory.pipeline_service_account_email
  }
}
