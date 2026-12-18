-- One review per order. 547 orders have more than one review in the source
-- (202 with different scores). Rule agreed for this project: keep the most
-- recently answered review. Ties are broken by creation time, then review_id,
-- so the choice is deterministic.

with reviews as (
    select * from {{ ref('stg_order_reviews') }}
),

ranked as (
    select
        *,
        count(*) over (partition by order_id) as reviews_for_order,
        row_number() over (
            partition by order_id
            order by review_answered_at desc, review_created_at desc, review_id
        ) as review_rank
    from reviews
)

select
    order_id,
    review_id,
    review_score,
    review_comment_message is not null as has_comment,
    review_created_at,
    review_answered_at,
    reviews_for_order
from ranked
where review_rank = 1
