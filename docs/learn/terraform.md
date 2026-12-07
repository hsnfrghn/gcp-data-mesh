# Terraform from scratch

Written for a Python/Django/SQL engineer meeting Terraform for the first time. Read top to bottom
once, then do the hands-on lab (section 8): it needs no cloud account.
Official docs: https://developer.hashicorp.com/terraform/language

## 1. What it is

Terraform is an **Infrastructure-as-Code (IaC)** tool. You write text files (`.tf`, in a language
called **HCL**) that describe the cloud things you want: a BigQuery dataset, a storage bucket, a
service account, the permissions between them. Terraform then makes the real cloud match the files.

`terraform` is a single binary that knows no cloud by itself. It downloads **providers**: plugins
that turn "I want a dataset" into the right API calls. `hashicorp/google` talks to GCP; others
exist for AWS, Azure, GitHub, Snowflake, Datadog, even files on your own disk.

Good to know for interviews: since 2023 Terraform uses the BSL licence; **OpenTofu** is the
open-source fork with the same language. At this level the code is interchangeable.

## 2. Why use it

| Without Terraform | With Terraform |
|---|---|
| Clicking in the web console ("ClickOps"): nobody knows what was set; you can't repeat it for prod | The files *are* the documentation; the same files build dev and prod |
| A bash script of `gcloud` commands: runs top to bottom, fails on the 2nd run ("already exists"), no preview, no clean-up | Declarative: a 2nd run changes nothing; `plan` previews; `destroy` removes exactly what it made |
| Infra changes reviewed by nobody | Changes go through a pull request; reviewers read the plan |
| Someone changes a setting by hand and nobody notices ("drift") | `plan` shows the drift and proposes to put it back |

In a consultancy like DataChef every client gets its own platform, so infra must be reproducible,
reviewable and removable. That's why the posting lists Terraform as a must-have.

## 3. Mental model (Django analogy)

| Terraform | Django |
|---|---|
| `.tf` files = desired state | `models.py` |
| provider | database backend (Postgres/MySQL driver) |
| `terraform plan` | `makemigrations` + `sqlmigrate`: show what would change |
| `terraform apply` | `migrate` |
| state file `terraform.tfstate` | the `django_migrations` table: what has been applied |

The big difference: Django keeps a **history** of migration files. Terraform keeps no history.
Every run compares three things and computes the diff from scratch:

1. **config**: what the `.tf` files say you want
2. **state**: what Terraform remembers having created
3. **reality**: what the cloud API reports right now

## 4. The workflow

```
write .tf -> terraform init -> terraform plan -> terraform apply -> ... -> terraform destroy
```

- `init`: run once per folder, and again after adding providers or modules. It downloads providers
  into `.terraform/` (gitignored) and writes `.terraform.lock.hcl`. Commit the lock file: it pins
  exact provider versions and checksums, like `uv.lock`.
- `fmt` auto-formats (like `ruff format`). `validate` checks syntax, types and references. Neither
  of them touches the cloud.
- `plan` reads reality through the API, compares, and prints actions:
  - `+` create, `~` update in place, `-` destroy
  - `-/+` **replace**: destroy, then create. Happens when an attribute can't change on a live object
    (e.g. a dataset's location). On a dataset or database that means **data loss**: always read the
    plan.
- `apply` shows the plan again, asks for `yes`, executes, and updates state.
- `destroy` deletes everything recorded in state.

## 5. The language (HCL) in 10 minutes

Everything is a **block**: `TYPE "LABEL" "LABEL" { argument = value }`.

```hcl
resource "google_bigquery_dataset" "raw" {   # TYPE comes from the provider, NAME is your nickname
  dataset_id = "orders_raw"                  # argument = value
  location   = var.location                  # reference to an input variable
}
```

Block kinds used in this repo:

| Block | Purpose | Use it as |
|---|---|---|
| `terraform { }` | settings: Terraform version, required providers, state backend | – |
| `provider "google" { }` | how to connect (project, region) | – |
| `resource "TYPE" "NAME" { }` | a real object Terraform creates and owns | `TYPE.NAME.attribute` |
| `variable "x" { }` | an input (function argument) | `var.x` |
| `locals { }` | named helper values | `local.x` |
| `output "x" { }` | a return value, printed after apply | `module.m.x` from a caller |
| `module "m" { source = "..." }` | call a folder of `.tf` files like a function | `module.m.output_name` |
| `data "TYPE" "NAME" { }` | read-only lookup of something that already exists (not used here) | `data.TYPE.NAME.attr` |

Expressions:

- **References** like `google_service_account.pipeline.email` read another resource's attribute.
  They also tell Terraform the **order**: it builds a dependency graph from references (like dbt's
  `ref()`), creates things in order, and runs independent ones in parallel.
- **Interpolation**: `"${var.domain}_raw"`, Terraform's f-string.
- **Functions**: `toset()`, `jsonencode()`, `can(regex(...))`. Built in (providers can add a few); you can't write your own in HCL.
- **`for_each`** makes one copy per map/set entry. Inside the block, use `each.key` / `each.value`.
  Instances are addressed `google_bigquery_dataset.this["raw"]`.

Variable values come from (highest priority first): `-var x=...` on the command line,
`*.tfvars` files, `TF_VAR_x` environment variables, then the `default`.

**Files:** Terraform loads *every* `.tf` file in a folder as one configuration. The names
`main.tf`, `variables.tf`, `outputs.tf` and `versions.tf` are only convention. One folder = one module;
the folder you run commands in is the **root module**.

## 6. State, in more depth

`terraform.tfstate` is a JSON file mapping each resource address to the real object's ID and
attributes, e.g. `module.orders.google_bigquery_dataset.this["raw"]` -> `projects/p/datasets/orders_raw`.

- It is how Terraform knows which real objects it owns.
- It can contain secrets, so it is **never committed** (gitignored here).
- Teams keep it in a **remote backend** (e.g. a GCS bucket) with locking, so two people can't apply
  at once and everyone sees the same state.
- Inspect it with `terraform state list` and `terraform state show ADDRESS`. Never hand-edit the JSON.

## 7. How this repo uses it

```
infra/terraform/
├── modules/domain_data_product/  # reusable "function": one domain's 2 datasets + service account + IAM
└── envs/dev/                     # root module: provider, landing bucket, the module called twice
                                  # (orders, inventory), external table over the inventory CSVs
```

What we can run without GCP: `fmt`, `init -backend=false` (don't set up any state storage) and
`validate`. That's `make tf-check`, and CI runs it too.

What we can't run: `plan` and `apply` against GCP need credentials and a real project, because plan
asks the Google APIs what exists. The lab below gives you the plan/apply/state experience anyway.
(With GCP access you would log in with `gcloud auth application-default login`; the Google provider
picks those credentials up automatically.)

## 8. Hands-on lab (no cloud, ~10 minutes)

`docs/learn/terraform-lab/main.tf` uses the `local` provider: it manages a **file** instead of a
cloud resource, but the workflow is identical. Read `main.tf` first (25 lines), then:

```bash
cd docs/learn/terraform-lab
terraform init                         # 1. downloads the provider: look inside .terraform/
terraform plan                         # 2. "+ create": nothing exists yet
terraform apply                        # 3. type yes: note.txt and terraform.tfstate appear
terraform state list                   # 4. what Terraform remembers owning
terraform state show local_file.note
terraform apply                        # 5. "No changes": running twice is safe (idempotent)
terraform plan -var 'greeting=hi'      # 6. "-/+ must be replaced": why replace, not update?
rm note.txt && terraform plan          # 7. drift: someone deleted it by hand; what does plan do?
terraform destroy                      # 8. clean up: the file and its state entry are gone

# 9. Experiment "lost state" (this is check question 1, in miniature):
terraform apply -auto-approve
rm terraform.tfstate*
terraform plan                         #    what does Terraform think exists now?
terraform destroy                      #    what does it delete? is note.txt still there?
ls
rm -f note.txt                         #    tidy up by hand
cd -
```

`note.txt`, state and `.terraform/` in the lab folder are gitignored.
