# DEVELOPMENT — how this repo is being built

Short, living write-up. Each step appends a section: **what was built**, **decisions**, **how to run**,
and **concepts** (the educational part, with analogies). Updated at the end of every step.

## Ground rules

- Two run modes: `local` (DuckDB + Beam DirectRunner, default, what CI runs) and `gcp`
  (BigQuery + Dataflow). Only local mode is executed: no GCP project is available (Step 0).
- Toolchain: Python 3.11 (pinned in `.python-version`), `uv` for deps, Terraform 1.17.1
  (installed to `~/.local/bin`), Docker for Airflow. Lint/format with `ruff`, tests with `pytest`.
- Code comments explain syntax and intent for a learner (see CLAUDE.md → Rules).
- Steps and status live in `HANDOFF.md`; learning Q&A in `LEARNING.md`.

## Step 0 — decision + toolchain

- Decided local-mode only; recorded in README → "Run modes" so the résumé wording can match later.
- Installed Python 3.11 via `uv`, Terraform via the release zip (checksum verified, no sudo).

## Step 1 — scaffold + synthetic data generator

**Built**
- `pyproject.toml` (uv): runtime deps are Beam[gcp], dbt-core + dbt-duckdb + dbt-bigquery, duckdb,
  faker, pyarrow; dev deps are pytest + ruff (line length 100). All dbt adapters resolve together on 1.x.
- `Makefile`: `setup`, `data`, `test`, `lint` work; `ingest`, `dbt`, `tf-check`, `airflow-up` are
  stubs that fail loudly until their step lands.
- `generator/generate.py`: `python -m generator.generate --start 2026-09-01 --days 60 --seed 42`.
  Output under `data/landing/` (gitignored):
  `products.csv`, `stores.csv`, `orders/date=…/events.jsonl`, `inventory/date=…/snapshot.csv`.
- `tests/test_generator.py`: determinism, different seed differs, bad data injected, layout/shape.

**Decisions**
- *Determinism:* one seeded `random.Random` drives everything, Faker uses `seed_instance`, and
  event ids are built from the seeded rng (plain `uuid4()` would break reproducibility).
- *Injected bad data* (constants at top of the file): ~1% malformed (missing `order_id`, bad
  timestamp, `qty <= 0`), ~0.5% exact duplicates, ~2% cancellations that always point at an order
  from an *earlier* day. Broken orders are never cancelled later.
- Each store keeps the same 60 SKUs for all days; stock drifts down and restocks below 10 units.
- Regenerating wipes `orders/` and `inventory/` first so a shorter run leaves no stale days.

**Concepts**
- *Event vs. snapshot:* an order is an event (a fact that happened once, so summing over time makes
  sense); stock on hand is a snapshot (state at a moment, so summing days is meaningless; take the
  latest or average it). Think append-only log vs. an overwritten row.
- *Why inject bad data:* it proves the pipeline's dead-letter path (Step 3) and dbt dedup/tests
  (Step 4) work, instead of hoping real data is clean.
- *Hive-style `date=YYYY-MM-DD/` folders:* one folder per day, so a single day can be reprocessed
  alone (idempotent re-runs, Airflow backfills). Like a Postgres table partitioned by date.

## Step 2 — Terraform module + dev env

**Built** (`infra/terraform/`)
- `modules/domain_data_product/` — inputs `project_id`, `domain`, `location`, `consumer_members`;
  creates datasets `<domain>_raw` and `<domain>_products` (via one `for_each`), a service account
  `<domain>-pipeline`, `dataEditor` for that account on both datasets, and `dataViewer` for
  consumers on `_products` only. Outputs: dataset ids and the account email.
- `envs/dev/` — provider (`europe-west4`), landing bucket (30-day lifecycle), the module called
  twice (`orders`, `inventory`), and an external BigQuery table `inventory_raw.snapshots` over the
  bucket's CSVs. `terraform.tfvars.example` shows the one required value; the real file is gitignored.
- `make tf-check` = `fmt -check` + `init -backend=false` + `validate`. Needs no cloud account.

**Decisions**
- Google provider pinned `~> 8.0` (current major is 8.x, not the 7.x in HANDOFF's default).
- Local state; a commented `backend "gcs"` block records the bootstrap problem (the state bucket
  can't be created by the config that stores its state in it).
- IAM uses `_iam_member` (adds one binding, non-authoritative) so it never wipes other people's access.
- Dataset/bucket `*_on_destroy` flags are demo conveniences, each commented as such.
- **Never applied** (no GCP project, see Step 0). Validation proves syntax and types, not that the
  cloud accepts the config.

**Learning material:** `docs/learn/terraform.md` (Terraform from scratch) and a no-cloud lab in
`docs/learn/terraform-lab/` using the `local` provider to practise plan/apply/state/destroy.

**Concepts**
- *Declarative:* describe the end state; Terraform diffs it against state and acts. Like Django
  migrations deriving ALTERs from models.
- *State:* Terraform's record of what it created; lose it and `apply` tries to create everything again.
- *Module:* function with variables (args), resources (body), outputs (return values).
- *`for_each`:* one resource block, many instances, keyed by map/set entries.
- *Least privilege by dataset:* consumers read `*_products`, never `*_raw`. That separation is the
  access-control form of "data as a product".
