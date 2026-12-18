-- One row per order summarising its items: counts, value, and the "primary"
-- seller and category (the ones with the highest item value in the order).
-- 1,278 orders have more than one seller; primary_seller_id picks one for
-- order-level reporting, while int_seller_orders keeps every seller.

with items as (
    select * from {{ ref('stg_order_items') }}
),

products as (
    select * from {{ ref('stg_products') }}
),

translations as (
    select * from {{ ref('stg_product_category_translation') }}
),

items_with_category as (
    select
        items.*,
        -- fall back to the Portuguese name when no translation exists (data_quality.md #7)
        coalesce(translations.product_category_name_english, products.product_category_name) as product_category
    from items
    left join products on items.product_id = products.product_id
    left join translations on products.product_category_name = translations.product_category_name
),

seller_value as (
    select
        order_id,
        seller_id,
        sum(price) as seller_items_value,
        row_number() over (partition by order_id order by sum(price) desc, seller_id) as seller_rank
    from items
    group by order_id, seller_id
),

top_item as (
    select
        order_id,
        product_category,
        row_number() over (partition by order_id order by price desc, order_item_id) as item_rank
    from items_with_category
),

totals as (
    select
        order_id,
        count(*)                   as item_count,
        count(distinct product_id) as product_count,
        count(distinct seller_id)  as seller_count,
        sum(price)                 as items_value,
        sum(freight_value)         as freight_value
    from items
    group by order_id
)

select
    totals.*,
    seller_value.seller_id    as primary_seller_id,
    top_item.product_category as primary_product_category
from totals
left join seller_value on totals.order_id = seller_value.order_id and seller_value.seller_rank = 1
left join top_item on totals.order_id = top_item.order_id and top_item.item_rank = 1
