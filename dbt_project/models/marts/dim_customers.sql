-- Grain: one row per real customer (customer_unique_id).
-- Describes the customer's first order (including whether it arrived late)
-- and whether they came back.
--
-- Repeat purchase definition:
--   a later order that is a valid purchase (not canceled/unavailable),
--   placed on a LATER CALENDAR DAY than the first order, and on or before
--   the analysis end date. Same-day second orders are excluded because they
--   are almost always one basket split into several orders, not a return visit.

{% set analysis_end = "cast('" ~ var('analysis_end_date') ~ "' as date)" %}

with orders as (
    select * from {{ ref('fct_orders') }}
),

first_orders as (
    select * from orders where customer_order_number = 1
),

later_purchases as (
    select
        later.customer_unique_id,
        min(later.purchased_at) as second_purchase_at
    from orders as later
    inner join first_orders as first
        on later.customer_unique_id = first.customer_unique_id
    where later.is_valid_purchase
      and cast(later.purchased_at as date) > cast(first.purchased_at as date)
      and cast(later.purchased_at as date) <= {{ analysis_end }}
    group by later.customer_unique_id
),

lifetime as (
    select
        customer_unique_id,
        count(*)                                        as total_orders,
        count(*) filter (where is_valid_purchase)       as valid_orders,
        sum(order_value) filter (where is_valid_purchase) as lifetime_value
    from orders
    group by customer_unique_id
)

select
    first.customer_unique_id,
    first.customer_state,
    first.customer_city,

    -- first order
    first.order_id                 as first_order_id,
    first.purchased_at             as first_purchased_at,
    first.purchase_month           as first_purchase_month,
    first.order_status             as first_order_status,
    first.is_delivered             as first_order_is_delivered,
    first.delay_days               as first_order_delay_days,
    first.delay_bucket             as first_order_delay_bucket,
    first.delay_bucket_order       as first_order_delay_bucket_order,
    first.is_late                  as first_order_is_late,
    first.review_score             as first_order_review_score,
    first.order_value              as first_order_value,

    -- lifetime
    lifetime.total_orders,
    lifetime.valid_orders,
    lifetime.lifetime_value,

    -- repeat behaviour
    later_purchases.second_purchase_at is not null as has_repeat_purchase,
    later_purchases.second_purchase_at,
    date_diff('day', cast(first.purchased_at as date), cast(later_purchases.second_purchase_at as date)) as days_to_repeat,
    date_diff('day', cast(first.purchased_at as date), {{ analysis_end }}) as days_observed,
    date_diff('day', cast(first.purchased_at as date), {{ analysis_end }}) >= 180 as has_full_180d_window,
    coalesce(
        date_diff('day', cast(first.purchased_at as date), cast(later_purchases.second_purchase_at as date)) <= 180,
        false
    ) as repeated_within_180d

from first_orders as first
inner join lifetime on first.customer_unique_id = lifetime.customer_unique_id
left join later_purchases on first.customer_unique_id = later_purchases.customer_unique_id
