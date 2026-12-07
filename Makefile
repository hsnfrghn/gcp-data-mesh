.PHONY: setup data ingest dbt test lint tf-check airflow-up

DAYS ?= 60

DBT := uv run dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt --target local

setup:        ## uv sync + dbt profile + dbt deps
	uv sync
	test -f dbt/profiles.yml || cp dbt/profiles.example.yml dbt/profiles.yml
	$(DBT) deps --project-dir dbt --profiles-dir dbt

data:         ## generate synthetic retail data into data/landing/
	uv run python -m generator.generate --start 2026-09-01 --days $(DAYS) --seed 42 --out data/landing

ingest:       ## Beam pipeline, local mode: one run per landed date
	for d in $$(ls data/landing/orders | sed 's/date=//'); do \
		uv run python -m pipelines.orders_ingest.pipeline --date $$d --mode local || exit 1; \
	done

dbt:          ## dbt build against DuckDB (run `make ingest` first)
	$(DBT) run-operation create_local_raw_views $(DBT_ARGS)
	$(DBT) source freshness $(DBT_ARGS)
	$(DBT) build $(DBT_ARGS)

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

airflow-up:   ## Airflow UI on :8080 (login: admin, password printed in the logs)
	docker compose -f airflow/docker-compose.yml up --build
