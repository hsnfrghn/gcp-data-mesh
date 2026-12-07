provider "google" {
  project = var.project_id
  region  = var.region
}

# Landing zone for the raw files the generator / upstream systems drop (the "gcp" run mode).
resource "google_storage_bucket" "landing" {
  name                        = "${var.project_id}-landing" # bucket names are globally unique
  location                    = var.location                # same location as the datasets
  uniform_bucket_level_access = true                        # IAM only, no per-object ACLs
  force_destroy               = true                        # DEMO ONLY: delete even if not empty
  labels                      = { managed_by = "terraform" }

  lifecycle_rule {
    condition {
      age = 30 # days
    }
    action {
      type = "Delete"
    }
  }
}

# One module call per domain. Adding a third domain (e.g. customers) = copy one block.
module "orders" {
  source = "../../modules/domain_data_product"

  project_id       = var.project_id
  domain           = "orders"
  location         = var.location
  consumer_members = var.consumer_members
}

module "inventory" {
  source = "../../modules/domain_data_product"

  project_id       = var.project_id
  domain           = "inventory"
  location         = var.location
  consumer_members = var.consumer_members
}

# An EXTERNAL table: BigQuery stores no data, it reads the CSV files in the bucket at query time.
# Handy for the inventory snapshots, which dbt then treats as a normal source table.
resource "google_bigquery_table" "inventory_snapshots" {
  project    = var.project_id
  dataset_id = module.inventory.raw_dataset_id # module output = dependency on the module
  table_id   = "snapshots"

  deletion_protection = false # DEMO ONLY: allow `terraform destroy` to drop it

  external_data_configuration {
    source_format = "CSV"
    autodetect    = false
    source_uris   = ["gs://${google_storage_bucket.landing.name}/landing/inventory/*"]

    csv_options {
      quote             = "\""
      skip_leading_rows = 1 # skip the header row
    }

    # jsonencode() turns an HCL list/map into the JSON string the API expects.
    schema = jsonencode([
      { name = "snapshot_date", type = "DATE", mode = "REQUIRED" },
      { name = "store_id", type = "STRING", mode = "REQUIRED" },
      { name = "sku", type = "STRING", mode = "REQUIRED" },
      { name = "on_hand_qty", type = "INTEGER", mode = "REQUIRED" },
    ])
  }
}
