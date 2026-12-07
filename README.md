# Retail Data Mesh on GCP

Terraform-defined GCP platform where two domains (orders, inventory) each own and publish a tested
dbt data product in BigQuery; a Python Beam pipeline (Dataflow-ready) ingests order events, and
Airflow schedules the runs and freshness checks.

Stack: Python · SQL · Terraform · BigQuery · Dataflow (Apache Beam) · dbt · Apache Airflow · DuckDB (local mode)

## Architecture

```mermaid
flowchart LR
    G[generator<br/>synthetic retail data] -->|JSONL events, CSV snapshots<br/>date= partitions| L[(data/landing<br/>or gs://bucket)]
    L --> B[Beam pipeline<br/>parse + validate]
    B -->|valid| R[(raw orders, order_lines<br/>Parquet or BigQuery)]
    B -->|invalid| D[(dead_letter)]
    R --> O["dbt orders domain<br/>stg → fct_orders → <b>orders__daily_sales</b>"]
    L --> I["dbt inventory domain<br/>stg → <b>inventory__stock_cover</b>"]
    O -->|public product + contract| I
    O --> W[(DuckDB or BigQuery<br/>orders_products)]
    I --> X[(inventory_products)]
    A[Airflow DAG<br/>retail_data_mesh_daily] -.orchestrates.-> B
    A -.-> O
    A -.-> I
    T[Terraform<br/>datasets, service accounts, IAM] -.provisions.-> W
    T -.-> X
```

## Data mesh in this repo

| Principle | Where it lives |
|---|---|
| Domain ownership | `dbt/models/orders/`, `dbt/models/inventory/`, `dbt/models/groups.yml`; one Terraform module call per domain in `infra/terraform/envs/dev/main.tf` (own datasets + service account) |
| Data as a product | one `access: public` model per domain with an **enforced contract**, tests and (orders) a freshness SLA: `orders__daily_sales`, `inventory__stock_cover` |
| Self-serve platform | `infra/terraform/modules/domain_data_product/`, the `Makefile` and the Airflow DAG. A new domain = one module block + one dbt folder |
| Federated governance | contracts on public models, `<domain>__<product>` naming, `private` everything else (a cross-domain `ref` to a private model fails the build), CI blocks merges that break any of it |

## Run modes (what was actually executed)

- **Local mode (default, what CI runs):** generator → Beam `DirectRunner` → Parquet → dbt on DuckDB.
  Executed end to end (60 days of data; 24/24 dbt nodes pass).
- **Airflow:** the DAG ran end to end with `airflow dags test` (Airflow 2.10.5, local mode). The
  Docker image / `make airflow-up` is written but **not executed** (Docker Hub refused the base-image pull).
- **GCP mode (BigQuery + Dataflow): not executed.** The author has no Google Cloud project with
  billing they are entitled to use. Terraform is formatted and validated in CI but **never
  applied**; the Beam BigQuery sink and the `bigquery` dbt target are written but untested.

## Quickstart (local)

```bash
make setup     # uv sync, dbt profile, dbt deps
make data      # synthetic data -> data/landing/   (DAYS=60 by default)
make ingest    # Beam, one run per day -> data/raw/
make dbt       # source freshness + dbt build (models + tests) on DuckDB
make test lint # unit tests, ruff
make tf-check  # terraform fmt + validate (no cloud needed)
make airflow-up  # UI on http://localhost:8080
```

Look at the result: `uv run python -c "import duckdb; print(duckdb.connect('data/warehouse.duckdb').sql('select * from inventory_products.inventory__stock_cover order by days_of_cover limit 10'))"`

## GCP quickstart (not executed)

```bash
cp infra/terraform/envs/dev/terraform.tfvars.example infra/terraform/envs/dev/terraform.tfvars  # set project_id
terraform -chdir=infra/terraform/envs/dev apply
gcloud storage cp -r data/landing gs://<project>-landing/landing
uv run python -m pipelines.orders_ingest.pipeline --mode gcp --date 2026-09-01 --project <project> \
  --landing gs://<project>-landing/landing --runner DataflowRunner --region europe-west4 \
  --temp_location gs://<project>-landing/tmp
GCP_PROJECT=<project> uv run dbt build --project-dir dbt --profiles-dir dbt --target bigquery
terraform -chdir=infra/terraform/envs/dev destroy   # stop the costs
```

## Data quality

- **Dead letter:** the Beam pipeline routes malformed events (bad JSON, missing ids, bad timestamp,
  `qty <= 0`, negative price) to `dead_letter` with the reason instead of failing the run.
- **Dedup:** duplicates (same `event_id`) are removed in dbt staging with `row_number()`.
- **Tests:** `unique`, `not_null`, `accepted_values`, `relationships`,
  `dbt_utils.unique_combination_of_columns` on every product grain, plus a singular test.
- **Contracts:** enforced on both public products; type drift fails the build.
- **Freshness SLA:** orders source warns after 26h and errors after 50h (`dbt source freshness`).
- **Idempotency:** re-running a date overwrites that date's partition; dbt models rebuild by key.

## Cost & teardown (GCP)

BigQuery is on-demand (pay per bytes scanned; tiny here), Dataflow is billed per job, the bucket
deletes objects after 30 days. `terraform destroy` removes everything (the demo sets
`force_destroy` / `delete_contents_on_destroy`; never do that with real data).

## What I'd do next in a real engagement

- Streaming ingestion via Pub/Sub → Dataflow instead of daily batch files.
- Slim CI (`dbt build --select state:modified+`) and a `terraform plan` comment on pull requests.
- Dataplex / a data catalog so consumers can discover the products.

More detail on decisions and concepts per step: `docs/DEVELOPMENT.md`.
