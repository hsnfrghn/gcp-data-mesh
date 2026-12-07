# The module body. `locals` are named values computed once and reused (like local variables).
locals {
  labels = {
    domain     = var.domain
    managed_by = "terraform"
  }

  # A map from a short key to the dataset id. We loop over it with for_each below.
  datasets = {
    raw      = "${var.domain}_raw"      # private landing zone for the domain's own pipeline
    products = "${var.domain}_products" # the published data product consumers may read
  }
}

# for_each creates one resource instance per map entry: google_bigquery_dataset.this["raw"]
# and google_bigquery_dataset.this["products"]. `each.key` / `each.value` are the current entry.
resource "google_bigquery_dataset" "this" {
  for_each = local.datasets

  project       = var.project_id
  dataset_id    = each.value
  location      = var.location
  friendly_name = each.value
  labels        = local.labels

  # DEMO ONLY: lets `terraform destroy` delete non-empty datasets. Never do this for real data.
  delete_contents_on_destroy = true
}

# The identity the domain's pipeline (Beam / dbt) runs as. Service accounts don't support labels.
resource "google_service_account" "pipeline" {
  project      = var.project_id
  account_id   = "${var.domain}-pipeline" # must be 6-30 chars, lowercase, digits, hyphens
  display_name = "${var.domain} domain pipeline"
}

# The pipeline may read AND write both of its own datasets.
# `google_..._iam_member` adds ONE binding and leaves other members alone (non-authoritative),
# unlike `_iam_policy` / `_iam_binding`, which would overwrite everyone else's access.
resource "google_bigquery_dataset_iam_member" "pipeline_editor" {
  for_each = local.datasets

  project    = var.project_id
  dataset_id = google_bigquery_dataset.this[each.key].dataset_id # reference = dependency edge
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}

# Consumers get read access to the PRODUCTS dataset only, never raw. This is the data-mesh point:
# you consume the published product, not the producer's internals.
# for_each needs a set or map, so toset() converts the list (and removes duplicates).
resource "google_bigquery_dataset_iam_member" "consumer_viewer" {
  for_each = toset(var.consumer_members)

  project    = var.project_id
  dataset_id = google_bigquery_dataset.this["products"].dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = each.value
}
