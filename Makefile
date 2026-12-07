.PHONY: setup data ingest dbt test lint tf-check airflow-up

DAYS ?= 60

setup:        ## uv sync + dbt deps (dbt deps arrives in Step 4)
	uv sync
	@echo "dbt deps: added in Step 4"

data:         ## generate synthetic retail data into data/landing/
	uv run python -m generator.generate --start 2026-09-01 --days $(DAYS) --seed 42 --out data/landing

ingest:       ## Beam pipeline, local mode (Step 3)
	@echo "not implemented yet (Step 3)" && false

dbt:          ## dbt build against DuckDB (Step 4)
	@echo "not implemented yet (Step 4)" && false

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

TF_DIR := infra/terraform

tf-check:     ## terraform fmt + init + validate (no cloud account needed)
	terraform fmt -check -recursive $(TF_DIR)
	terraform -chdir=$(TF_DIR)/envs/dev init -backend=false
	terraform -chdir=$(TF_DIR)/envs/dev validate

airflow-up:   ## Airflow UI on :8080 (Step 6)
	@echo "not implemented yet (Step 6)" && false
