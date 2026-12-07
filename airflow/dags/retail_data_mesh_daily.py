"""Daily orchestration: ingest one day of orders -> check freshness -> build each domain's product.

Airflow only ORCHESTRATES: the work is done by Beam and dbt, which the tasks shell out to.
They run from the project's own virtualenv (see airflow/Dockerfile), not Airflow's.
"""

import os
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT = os.environ.get("PROJECT_DIR", "/opt/project")
VENV = "/opt/venv/bin"
DBT = f"{VENV}/dbt"
DBT_ARGS = "--project-dir dbt --profiles-dir dbt --target local"

with DAG(
    dag_id="retail_data_mesh_daily",
    schedule="@daily",
    start_date=datetime(2026, 9, 1),
    catchup=False,  # don't auto-run every missed day; use `airflow dags backfill` on purpose
    max_active_runs=1,  # dbt writes one DuckDB file: never two runs at once
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["data-mesh"],
) as dag:
    # `{{ ds }}` is Jinja templating: the run's LOGICAL date (YYYY-MM-DD of the data interval start),
    # not "today". Re-running or backfilling a date therefore always processes that same day.
    # Every task is idempotent: Beam overwrites the day's folder, dbt rebuilds/merges by key.
    ingest_orders = BashOperator(
        task_id="ingest_orders",
        cwd=PROJECT,
        bash_command=f"{VENV}/python -m pipelines.orders_ingest.pipeline --date {{{{ ds }}}} --mode local",
    )
    dbt_source_freshness = BashOperator(
        task_id="dbt_source_freshness",
        cwd=PROJECT,
        bash_command=(
            f"{DBT} run-operation create_local_raw_views {DBT_ARGS} && "
            f"{DBT} source freshness {DBT_ARGS}"
        ),
    )
    dbt_build_orders = BashOperator(
        task_id="dbt_build_orders",
        cwd=PROJECT,
        bash_command=f"{DBT} build --select group:orders {DBT_ARGS}",
    )
    dbt_build_inventory = BashOperator(
        task_id="dbt_build_inventory",
        cwd=PROJECT,
        bash_command=f"{DBT} build --select group:inventory {DBT_ARGS}",
        sla=timedelta(
            hours=2
        ),  # flag the run in the UI if the final task finishes >2h after schedule
    )

    # `>>` sets the order: left runs before right.
    ingest_orders >> dbt_source_freshness >> dbt_build_orders >> dbt_build_inventory
