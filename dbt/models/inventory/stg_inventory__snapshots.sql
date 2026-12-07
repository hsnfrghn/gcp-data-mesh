select
    cast(snapshot_date as date) as snapshot_date,
    store_id,
    sku,
    cast(on_hand_qty as {{ dbt.type_bigint() }}) as on_hand_qty
from {{ source('inventory_raw', 'snapshots') }}
