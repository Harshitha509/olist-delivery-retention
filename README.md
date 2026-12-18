# Olist Delivery & Retention Analytics

Late deliveries don't really drive churn on Olist. They wreck reviews. This is an end-to-end pipeline and analysis of ~100K orders that shows where the late orders come from and what I'd fix first.

---

## Problem

Olist is a Brazilian e-commerce marketplace that connects small sellers to customers. Its public dataset covers **99,441 orders** placed between September 2016 and October 2018, across 9 tables (orders, items, payments, reviews, customers, sellers, products and more).

Customers on this marketplace rarely come back. This project asks:

1. **How much do late deliveries hurt review scores and repeat purchases?**
2. **Which sellers and regions cause most of the delays?**
3. **What do the poor reviews likely cost?**

The aim is a decision about where to act first, backed by tested data and honest uncertainty.

## Key results

Every number below comes from [`analysis/outputs/results.json`](analysis/outputs/results.json), which the pipeline regenerates on each run.

### 1. Late deliveries cost about 2 stars per review *(primary outcome)*

**6.8%** of delivered orders arrived after the promised date (6,534 of 96,470). Those orders average **2.27 stars, against 4.29** for orders delivered on time or early: **2.02 fewer stars** (95% CI 1.98 to 2.06).

| Delivered | Reviewed orders | Avg. review | Share rated 1–2 stars |
|---|---:|---:|---:|
| Early | 88,163 | 4.29 | 9.2% |
| On the promised day | 1,280 | 4.03 | 12.4% |
| 1–3 days late | 1,852 | 3.29 | 32.1% |
| 4–7 days late | 1,748 | 2.10 | 67.7% |
| 8–14 days late | 1,446 | 1.67 | 80.2% |
| 15+ days late | 1,335 | 1.72 | 78.4% |

- **62.4% of late orders get a 1–2 star review, against 9.3%** of on-time orders.
- **It is not a regional effect.** Comparing late and on-time orders *within* each state, late orders score lower in all 21 states with enough reviews, by 2.00 stars on average.
- This is observational data, so it shows an association, not proof of cause.

### 2. Repeat purchase is rare for everyone; the late-delivery effect is borderline *(secondary outcome)*

Among customers observed for at least 180 days:

| First order was… | Customers | Bought again within 180 days | Rate (95% CI) |
|---|---:|---:|---|
| On time or early | 52,463 | 1,060 | 2.02% (1.90–2.14%) |
| Late | 3,924 | 62 | 1.58% (1.23–2.02%) |

- The difference is **−0.44 percentage points** (95% CI −0.85 to −0.03, **p = 0.057**). The two standard methods disagree at the 95% level, so this is reported as **borderline**, not as a finding.
- The bigger story is that almost nobody returns. Only **0.48%** of a monthly cohort buys again in the following month.
- A late first delivery is therefore not what drives low retention. Low retention is the baseline.

### 3. Where the delays come from

- **Sellers.** Ranking by raw late counts is misleading: the 297 sellers with the most late orders (the top 10%) account for 74.0% of late orders, but they also handle 63.3% of all deliveries.
  - So instead, each of the **425 sellers with at least 50 delivered orders** was tested against the 6.7% average late rate. This used an exact binomial test with a Benjamini–Hochberg correction for running many tests.
  - **20 sellers are late significantly more often than average.** They handle **8.6% of deliveries but 15.2% of late orders** (a combined late rate of 11.8%).
- **Regions.** The destination matters more than the origin.
  - Deliveries to **MA (17.4% late)**, **CE (13.8%)**, **BA (12.2%)** and **RJ (12.1%, from 12,350 orders)** are late far more often than average.
  - By seller origin, the highest late rate is only 7.2% (SP), among states with 500 or more orders.
- **Timing.** Lateness comes in spikes.
  - The median month is **4.5%** late.
  - Orders placed in **March 2018 were 19.0% late**, February 2018 14.1%, and November 2017 (Black Friday) 12.4%.

### 4. What poor reviews likely cost: an **ESTIMATE**

| | Estimate |
|---|---|
| Extra 1–2 star reviews caused by lateness | **≈ 3,392** |
| Average rating of delivered orders | **4.156**, against 4.290 if late orders had been rated like on-time orders (−0.135) |
| Sales sitting in late orders that got a bad review | BRL 720,975 across 3,983 orders. This is *exposure*, not lost revenue. |
| Measurable lost repeat revenue | **≈ BRL 4,209** (95% CI BRL 307 to 8,111), built on the borderline repeat effect |

What this leaves out: the likely bigger cost is that lower ratings reduce *new-customer conversion*. This dataset has no traffic or conversion data, so that cost is named but not estimated. Every assumption is written in `results.json`.

**How things are defined**
- **Late:** delivered after the promised date, counted in calendar days.
- **Customer:** `customer_unique_id`, because Olist issues a new `customer_id` for every order.
- **Repeat purchase:** a non-canceled order placed on a *later calendar day* than the first order. Same-day second orders are excluded because they are split baskets, not return visits.
- **Analysis window:** ends 2018-08-31, because September and October 2018 contain only 20 orders.

## Dashboard

**Live dashboard:** [olist-delivery-insights.streamlit.app](https://olist-delivery-insights.streamlit.app/)

The Streamlit dashboard has six tabs: Overview, Delays vs reviews, Repeat purchases, Sellers & regions, Cohort retention, and Data quality. Each chart title states its finding, computed from the data. The dashboard reads only small parquet files in `app/data/`, so it needs no database.

**Overview:** KPI tiles, the key findings, and monthly trends showing the late-delivery spikes.

![Dashboard overview tab: KPI tiles, key findings, monthly orders and monthly late rate](docs/images/dashboard_overview.png)

**Delays vs reviews:** average rating and share of 1–2 star reviews by delay bucket, plus the labelled cost estimate.

![Dashboard delays vs reviews tab: review score and negative-review share by delay bucket](docs/images/dashboard_reviews.png)

## Architecture

```mermaid
flowchart LR
    A[("9 Olist CSVs<br/>data/raw")] -->|ingestion/load_raw.py| B[("DuckDB<br/>raw schema")]
    subgraph dbt ["dbt (116 tests)"]
        B --> C[staging<br/>9 models: rename + type]
        C --> D[intermediate<br/>6 models: business rules]
        D --> E[marts<br/>fct_orders, dims, 6 analysis marts]
        C -. failing rows .-> Q[("audit schema")]
    end
    E -->|analysis/run_analysis.py| F[/results.json/]
    E -->|analysis/export_app_data.py| G[/app/data/*.parquet/]
    F --> G
    G --> H[Streamlit dashboard]
    O{{Dagster}} -. orchestrates every step .-> B & dbt & F & G
```

- **Orchestration.** Dagster treats every table as an asset, and through `dagster-dbt` every dbt model becomes an asset and every dbt test an asset check. I chose Dagster over Airflow because it runs natively on Windows and because its asset graph doubles as documentation.
- **One command.** `python run_pipeline.py` runs the same graph without the UI. On my laptop the full pipeline (1,550,922 raw rows, dbt build with all tests, analysis and export) takes **48.9 seconds**.

![Dagster asset graph: ingestion → staging → intermediate → marts → analysis → dashboard data export](docs/images/dagster_marts.png)

## Data model

| Layer | Models | Purpose |
|---|---|---|
| `raw` | 9 tables | Exact copies of the CSVs, all text, with load metadata |
| `staging` | `stg_*` (9) | One per source table: snake_case names and proper types (timestamps, decimals). No business logic. |
| `intermediate` | `int_order_delivery`, `int_order_reviews`, `int_customer_orders`, `int_seller_orders`, item and payment summaries | Business rules, each defined once: delay buckets, one review per order, valid purchases, seller attribution |
| `marts` | `fct_orders`, `dim_customers`, `dim_sellers` | Star schema. Grain: one order / one real customer / one seller. |
| `marts` | `mart_delay_vs_review`, `mart_customer_repeat`, `mart_seller_delays`, `mart_state_delays`, `mart_monthly_cohorts`, `mart_monthly_delivery` | One small table per business question |

```mermaid
erDiagram
    dim_customers ||--o{ fct_orders : "customer_unique_id"
    dim_sellers ||--o{ fct_orders : "primary_seller_id"
    fct_orders {
        string order_id PK
        string customer_unique_id FK
        string primary_seller_id FK
        int delay_days
        bool is_late
        string delay_bucket
        decimal order_value
        int review_score
    }
    dim_customers {
        string customer_unique_id PK
        string first_order_delay_bucket
        bool has_repeat_purchase
        bool repeated_within_180d
    }
    dim_sellers {
        string seller_id PK
        string seller_state
        int delivered_orders
    }
```

Every model and column is documented in `schema.yml`.

## Data quality

**116 dbt tests: 106 pass, 10 warn, 0 fail.**

- **Severity is split on purpose.**
  - Key, relationship and accepted-value tests are set to *fail the build*, because if one of them breaks, the marts would be wrong.
  - Known problems in the source data are set to *warn*. They are reported on every run, and their failing rows are kept in an `audit` schema.
- **2,964 rows are flagged across those 10 tests** (one row can fail more than one test). The main ones:
  - 1,098 review rows belong to orders that have more than one review, some with conflicting scores. Rule applied: keep the most recently answered review.
  - 1,603 review rows share a review ID with another order.
  - 166 orders were handed to the carrier *before* they were purchased.
  - 8 orders are marked "delivered" but have no delivery date. They are excluded from the delay analysis.

Each issue, its row count and how it is handled is written up in [`docs/data_quality.md`](docs/data_quality.md).

## How to run

Requirements: Python 3.11+ on Windows, macOS or Linux. The commands below are for PowerShell.

```powershell
git clone https://github.com/Harshitha509/olist-delivery-retention.git
cd olist-delivery-retention
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 1. get the data (needs a Kaggle API token), or download the zip from Kaggle into data/raw/
kaggle datasets download -d olistbr/brazilian-ecommerce -p data/raw --unzip

# 2. run everything: ingest -> dbt build + tests -> analysis -> parquet export
python run_pipeline.py

# 3. open the dashboard
streamlit run app/streamlit_app.py

# optional: the Dagster UI with the asset graph (http://localhost:3000)
$env:DAGSTER_HOME = "$PWD\.dagster"; New-Item -ItemType Directory -Force .dagster | Out-Null
dagster dev -m orchestration.definitions

# tests: loader, stats helpers, asset graph, dashboard
python -m pytest tests
```

To run only the dashboard (no pipeline): `pip install -r app/requirements.txt`, then `streamlit run app/streamlit_app.py`. It works from the committed parquet files alone.

## What I learned

- **My first hypothesis was wrong.** I expected late deliveries to explain why customers don't return. Repeat purchase is about 2% for everyone, so delivery isn't the main problem there. The real damage shows up in reviews, which I only found because I kept both questions in the analysis.
- **"Repeat customer" is harder to define than it sounds.** 897 of the "second orders" were placed the same day as the first one, which means split baskets rather than loyalty. Counting them would have made repeat buying look about 40% higher than it is.
- **One comparison is rarely enough.** Late orders could have just been concentrated in states that review harshly. Comparing late and on-time orders within each state ruled that out.
- **Writing numbers by hand is risky.** I generated every chart title from the data. One title I'd written myself said all the confidence intervals overlapped, and the generated version showed that wasn't true.
- **The source data had real problems.** The tests flagged 10 of them, including 547 orders with more than one review. Each one needed a rule for how to handle it, and those rules are now written down in `docs/data_quality.md`.

## What I'd do next

- **Test later delivery estimates during peak weeks** as an A/B test in one region, watching checkout conversion as a guardrail.
- **Forecast weekly order volume** so carrier capacity can be booked before Black Friday and the Feb–Mar rush instead of after.
- **Look properly at retention.** At around 2% repeat purchase, Olist's bigger problem isn't delivery. I'd look at product categories, first-order experience and whether there's any reason to come back at all.
- **Make the pipeline incremental.** It rebuilds everything in under a minute today, which is fine for a static dataset. With live data I'd schedule the Dagster job with daily partitions and load only new orders.

## Tech stack

| Tool | Role | Why |
|---|---|---|
| Python 3.12 | Glue, ingestion, analysis | Standard for data work |
| DuckDB | Warehouse | Fast analytical SQL in a single file; no server to manage |
| dbt-core + dbt-duckdb | Transformations and tests | Version-controlled SQL, documentation and tests in one place |
| dbt_utils | Extra tests | Composite keys, ranges, cross-column checks |
| Dagster + dagster-dbt | Orchestration | Asset-based lineage; dbt models and tests appear automatically; runs natively on Windows |
| pandas | Analysis and export | Glue between DuckDB, JSON and parquet |
| Streamlit + Plotly | Dashboard | Python-only, free hosting on Streamlit Community Cloud |
| pytest | Python tests | Loader, statistics helpers, asset graph wiring, dashboard smoke tests |

Data: [Olist Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) (CC BY-NC-SA 4.0).
