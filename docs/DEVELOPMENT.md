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

## Step 3 — Beam ingestion pipeline

**Built:** `pipelines/orders_ingest/transforms.py` (pure parse/validate/row functions, no Beam) and
`pipeline.py` (read JSONL for one `--date` → `ParDo` with a `dead_letter` tagged output → orders /
order_lines / dead_letter rows → Parquet under `data/raw/<table>/date=…/`, or BigQuery in `gcp` mode).
`make ingest` loops over every landed date.

**Decisions:** no dedup in Beam (dbt does it). Local mode forces `DirectRunner` (Beam 2.77 defaults
to Prism). Re-running a date deletes that date's folder first (local) / uses `WRITE_TRUNCATE` on the
`table$YYYYMMDD` partition (gcp), so re-runs never duplicate. The gcp sink was **not executed**.

**Concepts:** *PCollection* (lazy, distributed dataset); *DoFn/ParDo* (per-element function, may emit
to several outputs); *tagged output* = dead-letter queue instead of crashing on bad rows; *runner*
(same code on DirectRunner or Dataflow).

## Steps 4–5 — dbt: orders + inventory domains

**Built** (`dbt/`): sources over `orders_raw` / `inventory_raw`; staging views that dedup with
`row_number() … = 1`; `fct_orders` (incremental, private); public products `orders__daily_sales` and
`inventory__stock_cover`, both with enforced contracts; `groups.yml`; tests (unique / not_null /
accepted_values / relationships / `unique_combination_of_columns` / one singular).

**Decisions**
- One source definition for both targets: on DuckDB the macro `create_local_raw_views` makes views
  over the Parquet/CSV files in schemas named like the BigQuery datasets. `make dbt` calls it first
  because `dbt source freshness` skips `on-run-start` hooks.
- `generate_schema_name` override: `+schema` is used verbatim (→ Terraform's datasets).
- `fct_orders` rebuilds every order that had any event in the last 3 days from *all* its events, so a
  cancel for an old order still lands. `merge` on BigQuery, `delete+insert` on DuckDB.
- Mesh rule needs `access: private` (same group only). `protected` still lets any model in the
  project ref it — found by testing: an inventory → `fct_orders` ref passed until it was `private`.
- Contract types use explicit `numeric(18, n)`; the unsized default failed the contract check.
- Inventory snapshots exist for every day, so they double as the date spine for the 28-day average.
- BigQuery target is **not executed**; type names in contracts were only validated on DuckDB.

**Concepts:** `source()` vs `ref()` (ref = FK between models, builds the DAG); materializations;
incremental = upsert of only new rows; tests are queries returning zero rows; contract = column
names/types as an API promise; groups + access = code-level domain ownership.

## Step 6 — Airflow

**Built** (`airflow/`): image from `apache/airflow:2.10.5-python3.11` plus a separate `/opt/venv`
(from `uv.lock`) for Beam/dbt so they don't clash with Airflow's pins; one-container
`airflow standalone` compose file; DAG `retail_data_mesh_daily`: ingest(`{{ ds }}`) → source freshness
→ dbt build orders → dbt build inventory, with retries, `max_active_runs=1`, `catchup=False`.

**Concepts:** DAG/task/operator; `{{ ds }}` = logical date, not "now"; idempotent tasks make retries
and backfills safe; Airflow orchestrates, Beam and dbt do the work.

**Verified:** `airflow dags test retail_data_mesh_daily 2026-09-05` under Airflow 2.10.5 (pip-installed
in a throwaway venv, with `/opt/venv` swapped for the project's `.venv`): all 4 tasks succeed.
**Not verified:** the Docker image and compose file. `docker compose build` failed with a 403 from
Docker Hub when fetching the `apache/airflow` base image (registry access from this machine), so
`make airflow-up` has never been run. The SLA parameter loaded without errors but was not exercised.

## Steps 7–8 — CI and README

`.github/workflows/ci.yml`: `python` (lint + tests), `dbt-local` (data with `DAYS=7` → ingest → dbt
build on DuckDB) and `terraform` (`make tf-check`). The `dbt-local` sequence was reproduced on a
fresh clone locally; the workflow itself has not run on GitHub yet. README is written to state only
what was executed. The optional GCP run was skipped (Step 0 decision).
