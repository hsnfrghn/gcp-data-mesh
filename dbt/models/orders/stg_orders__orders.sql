-- Latest row per event_id. The generator writes ~0.5% of events twice and Beam does NOT dedup,
-- so this window-function pattern is where duplicates die.
with ranked as (
    select
        *,
        row_number() over (partition by event_id order by ingested_at desc) as rn
    from {{ source('orders_raw', 'orders') }}
)

select
    event_id,
    event_type,
    cast(event_ts as {{ dbt.type_timestamp() }}) as event_ts,
    order_id,
    customer_id,
    store_id,
    ingested_at
from ranked
where rn = 1
