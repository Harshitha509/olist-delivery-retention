-- Grain: one row per (cohort_month, months_since_first).
-- Classic retention triangle. A customer's cohort is the month of their
-- first valid purchase; they are "active" in a later month if they made a
-- valid purchase in it. Month 0 is 100% by definition. Months with no
-- activity are filled with 0 so the heatmap has no gaps. Stops at the
-- analysis end date.

{% set analysis_end = "cast('" ~ var('analysis_end_date') ~ "' as date)" %}

with valid_orders as (
    select customer_unique_id, purchase_month
    from {{ ref('fct_orders') }}
    where is_valid_purchase and is_in_analysis_window
),

cohorts as (
    select customer_unique_id, min(purchase_month) as cohort_month
    from valid_orders
    group by customer_unique_id
),

cohort_sizes as (
    select cohort_month, count(*) as cohort_size
    from cohorts
    group by cohort_month
),

activity as (
    select
        cohorts.cohort_month,
        date_diff('month', cohorts.cohort_month, valid_orders.purchase_month) as months_since_first,
        count(distinct valid_orders.customer_unique_id) as active_customers
    from valid_orders
    inner join cohorts on valid_orders.customer_unique_id = cohorts.customer_unique_id
    group by 1, 2
),

grid as (
    select
        cohort_sizes.cohort_month,
        cohort_sizes.cohort_size,
        month_offset.months_since_first
    from cohort_sizes
    cross join lateral (
        select unnest(range(0, date_diff('month', cohort_sizes.cohort_month, date_trunc('month', {{ analysis_end }})) + 1)) as months_since_first
    ) as month_offset
)

select
    grid.cohort_month,
    grid.months_since_first,
    grid.cohort_size,
    coalesce(activity.active_customers, 0)                      as active_customers,
    coalesce(activity.active_customers, 0) / grid.cohort_size  as retention_rate
from grid
left join activity
    on grid.cohort_month = activity.cohort_month
   and grid.months_since_first = activity.months_since_first
order by grid.cohort_month, grid.months_since_first
