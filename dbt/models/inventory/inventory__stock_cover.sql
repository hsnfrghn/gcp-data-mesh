{{ config(materialized='table', access='public') }}

-- THE inventory data product. Grain: snapshot_date x store x sku.
-- Inventory reads sales ONLY through orders' public product (ref to orders__daily_sales);
-- referencing fct_orders here would fail the group/access check.
--
-- Date spine: there is one snapshot row per day per store x sku, so those rows ARE the spine.
-- LEFT JOIN + coalesce(...,0) turns "no sales that day" into 0. Without it a plain AVG would skip
-- missing days and overstate daily demand (so days_of_cover would look too low).
with daily as (
    select
        s.snapshot_date,
        s.store_id,
        s.sku,
        s.on_hand_qty,
        coalesce(d.units_sold, 0) as units_sold
    from {{ ref('stg_inventory__snapshots') }} as s
    left join {{ ref('orders__daily_sales') }} as d
        on d.sales_date = s.snapshot_date and d.store_id = s.store_id and d.sku = s.sku
),

windowed as (
    select
        *,
        -- Moving average over the current row and the 27 before it = 28 days.
        avg(units_sold) over (
            partition by store_id, sku
            order by snapshot_date
            rows between 27 preceding and current row
        ) as avg_daily_units_28d
    from daily
)

select
    snapshot_date,
    store_id,
    sku,
    on_hand_qty,
    cast(avg_daily_units_28d as numeric(18, 4)) as avg_daily_units_28d,
    cast(on_hand_qty / nullif(avg_daily_units_28d, 0) as numeric(18, 4)) as days_of_cover
from windowed
