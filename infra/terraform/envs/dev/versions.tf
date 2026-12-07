terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.0" # "~>" = allow 8.x updates, never 9.0 (the "pessimistic" operator)
    }
  }

  # Local state (a terraform.tfstate file, gitignored) is the default and fine for a demo.
  # For a team you store state remotely so everyone shares it and applies don't collide:
  #
  # backend "gcs" {
  #   bucket = "my-tfstate-bucket" # bootstrap problem: this bucket can't be created by the very
  #   prefix = "gcp-data-mesh/dev" # config that stores its state in it. Create it once by hand
  # }                              # (or with a tiny separate config), then add this block.
}
