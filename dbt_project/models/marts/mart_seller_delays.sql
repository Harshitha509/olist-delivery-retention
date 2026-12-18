-- Grain: one row per seller with at least one delivered order.
-- Counts are (order, seller) pairs: a late multi-seller order counts as late
-- for each of its sellers (delivery dates only exist per order).
-- Sellers are ranked by number of late orders, with cumulative shares so we
-- can ask "what share of late deliveries comes from the top 10% of sellers?"
-- and compare it to their share of all deliveries (big sellers naturally
-- have more late orders, so the delivery share is the fair baseline).

with seller_orders as (
    select * from {{ ref('int_seller_orders') }}
    where is_delivered
),

sellers as (
    select * from {{ ref('stg_sellers') }}
),

per_seller as (
    select
        seller_id,
        count(*)                                   as delivered_orders,
        count(*) filter (where is_late)            as late_orders,
        count(*) filter (where is_late) / count(*) as late_rate,
        avg(delay_days) filter (where is_late)     as avg_days_late_when_late,
        avg(delivery_days)                         as avg_delivery_days,
        avg(review_score)                          as avg_review_score
    from seller_orders
    group by seller_id
),

ranked as (
    select
        *,
        row_number() over (order by late_orders desc, delivered_orders desc, seller_id) as late_orders_rank,
        count(*) over () as total_sellers
    from per_seller
)

select
    ranked.seller_id,
    sellers.seller_state,
    sellers.seller_city,
    ranked.delivered_orders,
    ranked.late_orders,
    ranked.late_rate,
    ranked.avg_days_late_when_late,
    ranked.avg_delivery_days,
    ranked.avg_review_score,
    ranked.late_orders_rank,
    ranked.late_orders_rank <= ceil(0.10 * ranked.total_sellers) as is_top_10pct_by_late_orders,
    ranked.late_orders / sum(ranked.late_orders) over ()          as share_of_all_late_orders,
    ranked.delivered_orders / sum(ranked.delivered_orders) over () as share_of_all_delivered_orders,
    sum(ranked.late_orders) over (order by ranked.late_orders_rank)
        / sum(ranked.late_orders) over ()                         as cumulative_share_of_late_orders
from ranked
inner join sellers on ranked.seller_id = sellers.seller_id
order by ranked.late_orders_rank
