-- One row per (order, seller). Delivery dates exist only at order level, so
-- in the 1,278 multi-seller orders every seller shares the order's delay.
-- This is the base for seller- and seller-state-level delay metrics.

with items as (
    select * from {{ ref('stg_order_items') }}
),

delivery as (
    select * from {{ ref('int_order_delivery') }}
),

reviews as (
    select * from {{ ref('int_order_reviews') }}
),

seller_orders as (
    select
        order_id,
        seller_id,
        count(*)   as item_count,
        sum(price) as items_value
    from items
    group by order_id, seller_id
)

select
    seller_orders.order_id,
    seller_orders.seller_id,
    seller_orders.item_count,
    seller_orders.items_value,
    delivery.order_status,
    delivery.purchased_at,
    delivery.is_delivered,
    delivery.delivery_days,
    delivery.delay_days,
    delivery.is_late,
    delivery.delay_bucket,
    reviews.review_score
from seller_orders
inner join delivery on seller_orders.order_id = delivery.order_id
left join reviews on seller_orders.order_id = reviews.order_id
