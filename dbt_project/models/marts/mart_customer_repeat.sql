-- Grain: one row per delay bucket of the customer's FIRST order (6 rows).
-- Does a late first delivery make customers less likely to buy again?
-- Only customers whose first order was delivered (so lateness is known).
-- Two repeat measures:
--   repeat_rate      - any repeat purchase up to the analysis end date
--                      (customers acquired early have had more time)
--   repeat_rate_180d - repeat within 180 days, among customers observed for
--                      at least 180 days (a fair, equal-window comparison)
-- Sum the count columns across buckets to compare late vs not late.

with customers as (
    select * from {{ ref('dim_customers') }}
    where first_order_is_delivered
)

select
    first_order_delay_bucket                                        as delay_bucket,
    first_order_delay_bucket_order                                  as delay_bucket_order,
    bool_or(first_order_is_late)                                    as is_late,
    count(*)                                                        as customers,
    count(*) filter (where has_repeat_purchase)                     as repeat_customers,
    count(*) filter (where has_repeat_purchase) / count(*)          as repeat_rate,
    count(*) filter (where has_full_180d_window)                    as customers_with_180d_window,
    count(*) filter (where has_full_180d_window and repeated_within_180d) as repeat_180d_customers,
    (count(*) filter (where has_full_180d_window and repeated_within_180d))
        / nullif(count(*) filter (where has_full_180d_window), 0)  as repeat_rate_180d,
    avg(first_order_review_score)                                   as avg_first_order_review_score,
    avg(first_order_value)                                          as avg_first_order_value
from customers
group by first_order_delay_bucket, first_order_delay_bucket_order
order by delay_bucket_order
