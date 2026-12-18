-- Grain: one row per delay bucket (6 rows).
-- How review scores change as deliveries get later. Covers delivered orders
-- only (those with a measurable delay).

with delivered as (
    select * from {{ ref('fct_orders') }}
    where is_delivered
)

select
    delay_bucket,
    delay_bucket_order,
    bool_or(is_late)                                                as is_late,
    count(*)                                                        as delivered_orders,
    count(*) filter (where has_review)                              as reviewed_orders,
    avg(review_score)                                               as avg_review_score,
    avg(case when review_score = 1 then 1.0 else 0.0 end)
        filter (where has_review)                                   as share_1_star,
    avg(case when review_score = 5 then 1.0 else 0.0 end)
        filter (where has_review)                                   as share_5_star,
    avg(delivery_days)                                              as avg_delivery_days,
    avg(delay_days)                                                 as avg_delay_days
from delivered
group by delay_bucket, delay_bucket_order
order by delay_bucket_order
