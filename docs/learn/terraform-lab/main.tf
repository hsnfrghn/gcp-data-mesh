# A 5-minute Terraform lab that needs NO cloud account.
# The "local" provider manages files on your own disk instead of cloud resources, so you can
# practise the real workflow (init -> plan -> apply -> state -> destroy) for free.
# Steps: docs/learn/terraform.md -> "Hands-on lab".

terraform {
  required_version = ">= 1.6"

  required_providers {
    local = {
      source  = "hashicorp/local" # registry.terraform.io/hashicorp/local
      version = "~> 2.9"
    }
  }
}

# An input. Override with:  terraform plan -var 'greeting=hi'
variable "greeting" {
  description = "Text written into the file."
  type        = string
  default     = "hello"
}

# One resource = one real object Terraform owns. Here: a file. Its address is local_file.note.
resource "local_file" "note" {
  filename = "${path.module}/note.txt" # path.module = the folder this .tf file lives in
  content  = "${var.greeting} from terraform\n"
}

# Printed after apply; readable later with `terraform output`.
output "note_path" {
  value = local_file.note.filename
}
