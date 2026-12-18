-- Links every order to the real customer (customer_unique_id) and numbers
-- each customer's orders in time order. Also marks which orders count as a
-- real purchase: canceled and unavailable orders never reached the customer.

with orders as (
    select * from {{ ref('stg_orders') }}
),

customers as (
    select * from {{ ref('stg_customers') }}
)

select
    orders.order_id,
    customers.customer_unique_id,
    customers.customer_state,
    customers.customer_city,
    orders.purchased_at,
    orders.order_status not in ('canceled', 'unavailable') as is_valid_purchase,
    row_number() over (
        partition by customers.customer_unique_id
        order by orders.purchased_at, orders.order_id
    ) as customer_order_number
from orders
inner join customers on orders.customer_id = customers.customer_id
