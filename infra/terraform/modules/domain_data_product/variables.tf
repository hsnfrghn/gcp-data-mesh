# Input variables = the module's "function arguments".
# A variable without `default` is required: the caller must pass it.

variable "project_id" {
  description = "GCP project that will hold the datasets and the service account."
  type        = string
}

variable "domain" {
  description = "Business domain that owns this data product, e.g. orders or inventory."
  type        = string

  # A validation block rejects bad input at plan/validate time, like a Django model validator.
  # Lowercase letters/digits only: the value ends up in dataset ids (underscores allowed)
  # and in a service account id (hyphens allowed, 6-30 chars), so this is the safe subset.
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,14}$", var.domain))
    error_message = "domain must be 2-15 chars: lowercase letters/digits, starting with a letter."
  }
}

variable "location" {
  description = "BigQuery location for the datasets. EU is a multi-region."
  type        = string
  default     = "EU"
}

variable "consumer_members" {
  description = "IAM members allowed to READ the data product, e.g. [\"group:analysts@example.com\"]."
  type        = list(string)
  default     = []
}
