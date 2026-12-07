-- A singular test: any rows returned = failure.
select * from {{ ref('orders__daily_sales') }} where revenue < 0 or units_sold < 0
