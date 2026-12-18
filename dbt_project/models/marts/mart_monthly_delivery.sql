-- Grain: one row per purchase month (up to the analysis end date).
-- Volume, late rate and review score over time, for the dashboard overview.

with orders as (
    select * from {{ ref('fct_orders') }}
    where is_in_analysis_window
)

select
    purchase_month,
    count(*)                                            as orders,
    count(*) filter (where is_valid_purchase)           as valid_orders,
    count(*) filter (where is_delivered)                as delivered_orders,
    count(*) filter (where is_late)                     as late_orders,
    count(*) filter (where is_late)
        / nullif(count(*) filter (where is_delivered), 0) as late_rate,
    avg(review_score) filter (where is_delivered)       as avg_review_score,
    sum(order_value) filter (where is_valid_purchase)   as valid_order_value
from orders
group by purchase_month
order by purchase_month
