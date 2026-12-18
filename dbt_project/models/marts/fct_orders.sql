-- Grain: one row per order (all 99,441, every status).
-- The central fact table: who bought, when, what it was worth, how the
-- delivery went and how the customer rated it.

with orders as (
    select * from {{ ref('stg_orders') }}
),

customer_orders as (
    select * from {{ ref('int_customer_orders') }}
),

delivery as (
    select * from {{ ref('int_order_delivery') }}
),

items as (
    select * from {{ ref('int_order_items_summary') }}
),

payments as (
    select * from {{ ref('int_order_payments_summary') }}
),

reviews as (
    select * from {{ ref('int_order_reviews') }}
)

select
    -- keys
    orders.order_id,
    orders.customer_id,
    customer_orders.customer_unique_id,
    items.primary_seller_id,

    -- order context
    orders.order_status,
    customer_orders.is_valid_purchase,
    customer_orders.customer_order_number,
    customer_orders.customer_order_number = 1 as is_first_order,
    customer_orders.customer_state,
    customer_orders.customer_city,
    items.primary_product_category,
    payments.primary_payment_type,

    -- timestamps
    orders.purchased_at,
    cast(date_trunc('month', orders.purchased_at) as date) as purchase_month,
    cast(orders.purchased_at as date) <= cast('{{ var("analysis_end_date") }}' as date) as is_in_analysis_window,
    orders.approved_at,
    orders.delivered_to_carrier_at,
    orders.delivered_to_customer_at,
    orders.estimated_delivery_date,

    -- delivery performance
    delivery.is_delivered,
    delivery.delivery_days,
    delivery.delay_days,
    delivery.is_late,
    delivery.delay_bucket,
    delivery.delay_bucket_order,

    -- value (BRL)
    coalesce(items.item_count, 0)  as item_count,
    coalesce(items.seller_count, 0) as seller_count,
    items.items_value,
    items.freight_value,
    items.items_value + items.freight_value as order_value,
    payments.payment_total,

    -- satisfaction
    reviews.review_id,
    reviews.review_score,
    reviews.review_id is not null as has_review,
    reviews.has_comment as review_has_comment

from orders
left join customer_orders on orders.order_id = customer_orders.order_id
left join delivery on orders.order_id = delivery.order_id
left join items on orders.order_id = items.order_id
left join payments on orders.order_id = payments.order_id
left join reviews on orders.order_id = reviews.order_id
