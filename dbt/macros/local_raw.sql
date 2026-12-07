{#- LOCAL MODE ONLY. On BigQuery the raw tables already exist (Beam / Terraform created them).
    On DuckDB we fake them: views over the Parquet/CSV files, in the same schema names, so the
    source definitions are identical for both targets. -#}
{% macro create_local_raw_views() %}
  {% if target.type == 'duckdb' %}
    {% set statements = [
      "create schema if not exists orders_raw",
      "create schema if not exists inventory_raw",
      "create or replace view orders_raw.orders as select * from read_parquet('data/raw/orders/*/*.parquet')",
      "create or replace view orders_raw.order_lines as select * from read_parquet('data/raw/order_lines/*/*.parquet')",
      "create or replace view inventory_raw.snapshots as select * from read_csv('data/landing/inventory/*/snapshot.csv', header=true, types={'snapshot_date': 'DATE'})",
    ] %}
    {% for sql in statements %}
      {% do run_query(sql) %}
    {% endfor %}
  {% endif %}
{% endmacro %}
