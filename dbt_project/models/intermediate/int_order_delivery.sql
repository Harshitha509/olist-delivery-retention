-- One row per order with delivery timing and lateness.
-- delay_days = actual delivery date - promised (estimated) delivery date,
-- in calendar days. Positive = late, 0 = delivered on the promised day,
-- negative = early. Only orders with status 'delivered' AND a delivery date
-- get a delay (see docs/data_quality.md, issues #3 and #4).

with orders as (
    select * from {{ ref('stg_orders') }}
),

with_delay as (
    select
        order_id,
        order_status,
        purchased_at,
        delivered_to_customer_at,
        estimated_delivery_date,
        order_status = 'delivered' and delivered_to_customer_at is not null as is_delivered,
        case
            when order_status = 'delivered' and delivered_to_customer_at is not null
            then date_diff('day', cast(purchased_at as date), cast(delivered_to_customer_at as date))
        end as delivery_days,
        case
            when order_status = 'delivered' and delivered_to_customer_at is not null
            then date_diff('day', estimated_delivery_date, cast(delivered_to_customer_at as date))
        end as delay_days
    from orders
),

bucketed as (
    select
        *,
        delay_days > 0 as is_late,
        case
            when delay_days is null then null
            when delay_days < 0 then 'early'
            when delay_days = 0 then 'on time'
            when delay_days <= 3 then '1-3 days late'
            when delay_days <= 7 then '4-7 days late'
            when delay_days <= 14 then '8-14 days late'
            else '15+ days late'
        end as delay_bucket,
        case
            when delay_days is null then null
            when delay_days < 0 then 1
            when delay_days = 0 then 2
            when delay_days <= 3 then 3
            when delay_days <= 7 then 4
            when delay_days <= 14 then 5
            else 6
        end as delay_bucket_order
    from with_delay
)

select * from bucketed
