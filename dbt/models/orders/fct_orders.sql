{#- `merge` is BigQuery's upsert; DuckDB has no MERGE here, so delete the keys and re-insert. -#}
{{
    config(
        materialized='incremental',
        unique_key='order_id',
        incremental_strategy='merge' if target.type == 'bigquery' else 'delete+insert',
    )
}}

-- One row per order. Cancel events can arrive days after the order, so on incremental runs we
-- find the orders that had ANY event recently and rebuild those orders from ALL their events.
with touched as (
    select distinct order_id
    from {{ ref('stg_orders__orders') }}
    {% if is_incremental() %}
    -- `is_incremental()` is false on the first run / --full-refresh, true on later runs.
    -- {{ this }} = this model's own existing table; the 3-day lookback catches late events.
    where event_ts >= (select {{ dbt.dateadd('day', -3, 'max(placed_at)') }} from {{ this }})
    {% endif %}
),

placed as (
    select e.* from {{ ref('stg_orders__orders') }} as e
    inner join touched using (order_id)
    where e.event_type = 'order_placed'
),

cancelled as (
    select distinct order_id from {{ ref('stg_orders__orders') }}
    where event_type = 'order_cancelled'
),

amounts as (
    select event_id, sum(line_amount) as order_amount
    from {{ ref('stg_orders__order_lines') }}
    group by event_id
)

select
    p.order_id,
    p.event_ts as placed_at,
    p.store_id,
    p.customer_id,
    case when c.order_id is not null then 'cancelled' else 'placed' end as status,
    coalesce(a.order_amount, 0) as order_amount
from placed as p
left join cancelled as c on c.order_id = p.order_id
left join amounts as a on a.event_id = p.event_id
