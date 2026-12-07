with ranked as (
    select
        *,
        row_number() over (partition by event_id, line_no order by ingested_at desc) as rn
    from {{ source('orders_raw', 'order_lines') }}
)

select event_id, order_id, line_no, sku, qty, unit_price, line_amount
from ranked
where rn = 1
