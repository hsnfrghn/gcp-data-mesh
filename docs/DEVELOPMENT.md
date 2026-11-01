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
