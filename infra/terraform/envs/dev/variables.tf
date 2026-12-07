variable "project_id" {
  description = "GCP project id. Set it in terraform.tfvars (gitignored), see terraform.tfvars.example."
  type        = string
}

variable "region" {
  description = "Region for the provider default. europe-west4 = Netherlands."
  type        = string
  default     = "europe-west4"
}

variable "location" {
  description = "Location for BigQuery datasets and the landing bucket (EU multi-region)."
  type        = string
  default     = "EU"
}

variable "consumer_members" {
  description = "Who may read the published data products, e.g. [\"group:analysts@example.com\"]."
  type        = list(string)
  default     = []
}
