FROM apache/airflow:2.10.5-python3.11

# Beam and dbt pin versions that clash with Airflow's own pinned dependencies. So they live in a
# SEPARATE virtualenv (/opt/venv) and the DAG calls its binaries. Airflow itself stays untouched.
USER root
RUN pip install --no-cache-dir uv
RUN mkdir /opt/venv && chown airflow /opt/venv
USER airflow
COPY pyproject.toml uv.lock /tmp/project/
# --frozen = use uv.lock exactly; --no-dev = skip pytest/ruff; --no-install-project = deps only.
RUN cd /tmp/project && UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --frozen --no-dev --no-install-project
