-- One row per order with the total paid and the main payment method
-- (the one with the largest amount).

with payments as (
    select * from {{ ref('stg_order_payments') }}
),

ranked as (
    select
        *,
        row_number() over (partition by order_id order by payment_value desc, payment_sequential) as payment_rank
    from payments
)

select
    order_id,
    sum(payment_value)                                       as payment_total,
    count(*)                                                 as payment_count,
    max(case when payment_rank = 1 then payment_type end)    as primary_payment_type,
    max(payment_installments)                                as max_installments
from ranked
group by order_id
