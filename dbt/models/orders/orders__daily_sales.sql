{{ config(materialized='table', access='public') }}

-- THE orders data product. Grain: one row per sales_date x store x sku (cancelled orders excluded).
-- The column names/types are fixed by the contract in _orders__models.yml.
select
    cast(o.placed_at as date) as sales_date,
    o.store_id as store_id,
    l.sku as sku,
    cast(sum(l.qty) as {{ dbt.type_bigint() }}) as units_sold,
    cast(sum(l.line_amount) as numeric(18, 2)) as revenue,
    cast(count(distinct o.order_id) as {{ dbt.type_bigint() }}) as orders_count
from {{ ref('fct_orders') }} as o
inner join {{ ref('stg_orders__orders') }} as e
    on e.order_id = o.order_id and e.event_type = 'order_placed'
inner join {{ ref('stg_orders__order_lines') }} as l on l.event_id = e.event_id
where o.status = 'placed'
group by 1, 2, 3
