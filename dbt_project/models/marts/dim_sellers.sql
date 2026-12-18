-- Grain: one row per seller (all 3,095, including sellers with no orders).
-- Descriptive attributes and sales volume. Delay metrics live in
-- mart_seller_delays.

with sellers as (
    select * from {{ ref('stg_sellers') }}
),

seller_orders as (
    select * from {{ ref('int_seller_orders') }}
),

volume as (
    select
        seller_id,
        count(*)                                  as orders,
        count(*) filter (where is_delivered)      as delivered_orders,
        sum(item_count)                           as items_sold,
        sum(items_value)                          as items_revenue,
        min(purchased_at)                         as first_order_at,
        max(purchased_at)                         as last_order_at
    from seller_orders
    group by seller_id
)

select
    sellers.seller_id,
    sellers.seller_city,
    sellers.seller_state,
    coalesce(volume.orders, 0)           as orders,
    coalesce(volume.delivered_orders, 0) as delivered_orders,
    coalesce(volume.items_sold, 0)       as items_sold,
    coalesce(volume.items_revenue, 0)    as items_revenue,
    volume.first_order_at,
    volume.last_order_at
from sellers
left join volume on sellers.seller_id = volume.seller_id
