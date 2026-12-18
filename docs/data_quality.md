# Data quality

The staging layer has **53 dbt tests** (unique, not_null, relationships,
accepted_values, ranges and cross-column logic checks). On the full dataset
**43 pass and 10 flag real issues in the source data**. None of them are
caused by the pipeline; they are how the data arrives from Olist.

How failures are treated:

- **Key and relationship tests are `error`.** Primary keys, the
  orders → customers / items → orders / items → sellers / items → products
  links and order status values all pass. If any of them breaks, `dbt build`
  stops, because the marts would be wrong.
- **Known source issues are `warn`.** They are reported on every run but do
  not block the pipeline. Each one has a documented handling rule below.
- **Failing rows are kept.** `store_failures` writes them to the `audit`
  schema in DuckDB (e.g. `select * from audit.one_review_per_order`), so they
  can be inspected and counted in the dashboard.

Counts below are from `dbt build` on the Kaggle snapshot
(99,441 orders, Sept 2016 – Oct 2018).

## Issues found by tests

| # | Test | What it checks | Flagged | Impact & handling |
|---|------|----------------|---------|-------------------|
| 1 | `review_id_is_unique` | Each review_id appears once | 789 review_ids, covering 1,603 rows | The same review (same score, same date) is attached to several orders — likely one survey answered for orders placed together. Not a problem once reviews are keyed by order (see #2). The real grain `review_id + order_id` is unique (test passes). |
| 2 | `one_review_per_order` | Each order has at most one review | 547 orders, covering 1,098 rows | 202 of these orders have reviews with *different* scores. **Handling:** `int_order_reviews` keeps the most recently answered review per order, so each order counts once in review-score analysis. |
| 3 | `delivered_orders_have_delivery_date` | Status `delivered` ⇒ delivery date present | 8 orders | Delay cannot be computed. **Handling:** excluded from delay and review-vs-delay analysis; still counted as orders. |
| 4 | `undelivered_orders_have_no_delivery_date` | Status not `delivered` ⇒ no delivery date | 6 orders (all `canceled`) | Status is the source of truth. **Handling:** treated as canceled, not delivered; excluded from delay analysis. |
| 5 | `carrier_handoff_not_before_purchase` | Carrier pick-up ≥ purchase time | 166 orders | Median gap is about 1 hour (likely clock/timezone noise); the worst case is 171 days. The delay metric uses the *customer* delivery date, not the carrier date, so this does not affect results. **Handling:** flagged only. |
| 6 | `customer_delivery_not_before_carrier_handoff` | Customer delivery ≥ carrier pick-up | 23 orders | Median gap 40 hours, max 386 hours. Same reasoning as #5. **Handling:** flagged only; customer delivery date used as-is. |
| 7 | `product_category_has_translation` | Every category has an English name | 13 products in 2 categories (`pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`) | **Handling:** fall back to the Portuguese name when no translation exists. |
| 8 | `payment_type_is_known` | Payment type in credit_card / boleto / voucher / debit_card | 1 unexpected value (`not_defined`), 3 rows | All 3 rows belong to canceled orders with value 0.00. No revenue impact. **Handling:** flagged only. |
| 9 | `payment_installments_at_least_one` | Instalments ≥ 1 | 2 rows | Credit card payments with 0 instalments; payment values look normal. **Handling:** flagged only; the payment value is still used. |
| 10 | `geolocation_inside_brazil` | Lat/long inside Brazil's bounding box | 42 rows | Geolocation is not joined to anything yet. **Handling:** filter these out if maps are added. |

Note on counts: dbt's `unique` and `accepted_values` tests count *distinct
failing values*, not rows; the row counts above were checked separately.

## Other observations (not test failures)

These are features of the data that the analysis must respect:

- **`customer_id` is per order, not per person.** There are 99,441
  customer_ids but only 96,096 `customer_unique_id`s. Repeat-purchase
  analysis must use `customer_unique_id`. A test (`unique` on
  `stg_orders.customer_id`) confirms one customer_id per order.
- **768 orders have no review**, so review analysis covers slightly fewer
  orders than delay analysis.
- **775 orders have no items**, almost all `unavailable` (603) or
  `canceled` (164). They carry no revenue and no seller.
- **1 order has no payment record.**
- **610 products have no category** (and no name/description lengths).
- Free-text review comments are optional: about 88% of rows have no title
  and 59% have no message.
