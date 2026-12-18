-- Grain: one row per (state_role, state).
-- Late rates by Brazilian state from two angles:
--   'customer' - where the parcel was going (destination), order level
--   'seller'   - where the parcel came from (origin), (order, seller) level
-- Small states have few orders; check delivered_orders before reading a rate.

with customer_side as (
    select
        'customer'                                 as state_role,
        customer_state                             as state,
        count(*)                                   as delivered_orders,
        count(*) filter (where is_late)            as late_orders,
        count(*) filter (where is_late) / count(*) as late_rate,
        avg(delay_days)                            as avg_delay_days,
        avg(delivery_days)                         as avg_delivery_days,
        avg(review_score)                          as avg_review_score
    from {{ ref('fct_orders') }}
    where is_delivered
    group by customer_state
),

seller_side as (
    select
        'seller'                                   as state_role,
        sellers.seller_state                       as state,
        count(*)                                   as delivered_orders,
        count(*) filter (where is_late)            as late_orders,
        count(*) filter (where is_late) / count(*) as late_rate,
        avg(delay_days)                            as avg_delay_days,
        avg(delivery_days)                         as avg_delivery_days,
        avg(review_score)                          as avg_review_score
    from {{ ref('int_seller_orders') }} as seller_orders
    inner join {{ ref('stg_sellers') }} as sellers on seller_orders.seller_id = sellers.seller_id
    where seller_orders.is_delivered
    group by sellers.seller_state
)

select * from customer_side
union all
select * from seller_side
