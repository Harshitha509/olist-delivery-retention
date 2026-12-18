"""Compute the headline metrics and write them to analysis/outputs/results.json.

Every number quoted in the README comes from this file's output.

Story structure (agreed before writing):
  1. PRIMARY outcome   - review score: how much do late deliveries hurt ratings?
  2. SECONDARY outcome - repeat purchase, with 95% confidence intervals so the
                         small samples are visible.
  3. WHERE delays come from - sellers that are late significantly more often
                         than average (minimum volume, multiple-testing
                         corrected), plus states.
  4. ESTIMATE of what poor reviews cost, with every assumption written down.

Run from the project root (after the dbt build):
    python analysis/run_analysis.py
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from analysis.stats import (  # noqa: E402
    benjamini_hochberg,
    binomial_upper_tail,
    mean_difference,
    mean_interval,
    proportion_difference,
    wilson_interval,
)

DB_PATH = PROJECT_ROOT / "warehouse" / "olist.duckdb"
DBT_TARGET = PROJECT_ROOT / "dbt_project" / "target"
RESULTS_PATH = PROJECT_ROOT / "analysis" / "outputs" / "results.json"

RAW_TABLES = [
    "customers", "geolocation", "order_items", "order_payments", "order_reviews",
    "orders", "products", "sellers", "product_category_name_translation",
]
MIN_SELLER_ORDERS = 50       # sellers below this are too small to test fairly
MIN_STATE_ORDERS = 500       # states below this are too small to rank
MIN_STRATUM_REVIEWS = 30     # per group, for the within-state review check
FALSE_DISCOVERY_RATE = 0.05  # Benjamini-Hochberg level for the seller test
NEGATIVE_REVIEW_SCORES = (1, 2)


# --------------------------------------------------------------------- helpers
def rounded(value, digits: int = 4):
    """Round floats (and pairs of floats) for readability; leave other values alone."""
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, tuple):
        return [rounded(v, digits) for v in value]
    return value


def query_one(con: duckdb.DuckDBPyConnection, sql: str) -> tuple:
    """Run a query that returns a single row."""
    return con.execute(sql).fetchone()


def query_dicts(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    """Run a query and return rows as dictionaries."""
    return con.execute(sql).df().to_dict(orient="records")


# --------------------------------------------------------- dataset & quality
def dataset_counts(con) -> dict:
    """Headline counts: orders, real customers, sellers and raw rows ingested."""
    raw_rows = {t: query_one(con, f"select count(*) from raw.{t}")[0] for t in RAW_TABLES}
    first, last = query_one(con, "select min(purchased_at)::date, max(purchased_at)::date from marts.fct_orders")
    return {
        "total_orders": query_one(con, "select count(*) from marts.fct_orders")[0],
        "total_customers": query_one(con, "select count(*) from marts.dim_customers")[0],
        "total_sellers": query_one(con, "select count(*) from marts.dim_sellers")[0],
        "raw_rows_processed": sum(raw_rows.values()),
        "raw_rows_by_table": raw_rows,
        "first_order_date": str(first),
        "last_order_date": str(last),
    }


def flagged_rows_for_test(con, audit_table: str) -> int:
    """Rows behind a failing test, read from its stored failures in the audit schema.

    unique / accepted_values tests store one row per bad VALUE with an
    n_records column; the other tests store one row per bad record.
    """
    columns = [row[0] for row in con.execute(f"describe audit.{audit_table}").fetchall()]
    if "n_records" in columns:
        return int(query_one(con, f"select sum(n_records) from audit.{audit_table}")[0])
    return query_one(con, f"select count(*) from audit.{audit_table}")[0]


def distinct_values_flagged(con, audit_table: str) -> int:
    """Distinct failing values behind a test: one row per value in the audit table.

    For one_review_per_order this is the number of ORDERS with more than one
    review (rows_flagged counts the review rows behind them).
    """
    return query_one(con, f"select count(*) from audit.{audit_table}")[0]


def data_quality_summary(con, target_dir: Path = DBT_TARGET) -> dict:
    """dbt test results from the latest build, with true flagged-row counts."""
    run_results = json.loads((target_dir / "run_results.json").read_text(encoding="utf-8"))
    manifest = json.loads((target_dir / "manifest.json").read_text(encoding="utf-8"))
    tests = [r for r in run_results["results"] if r["unique_id"].startswith("test.")]

    flagged = {}
    for test in tests:
        if test["status"] == "pass":
            continue
        node = manifest["nodes"][test["unique_id"]]
        flagged[node["name"]] = {
            "severity": node["config"]["severity"].lower(),
            "rows_flagged": flagged_rows_for_test(con, node["alias"]),
            "distinct_values_flagged": distinct_values_flagged(con, node["alias"]),
        }
    return {
        "tests_run": len(tests),
        "tests_passed": sum(t["status"] == "pass" for t in tests),
        "tests_warned": sum(t["status"] == "warn" for t in tests),
        "tests_failed": sum(t["status"] in ("fail", "error") for t in tests),
        "rows_flagged_total": sum(f["rows_flagged"] for f in flagged.values()),
        "rows_flagged_note": "Summed across tests; one row can fail more than one test. Details in docs/data_quality.md.",
        "flagged_tests": flagged,
    }


# ------------------------------------------------------------------ delivery
def delivery_summary(con) -> dict:
    """How many delivered orders were late, overall and by delay bucket."""
    delivered, late = query_one(con, """
        select count(*), count(*) filter (where is_late)
        from marts.fct_orders where is_delivered
    """)
    buckets = query_dicts(con, """
        select delay_bucket, delivered_orders
        from marts.mart_delay_vs_review order by delay_bucket_order
    """)
    return {
        "delivered_orders": delivered,
        "late_orders": late,
        "late_rate": rounded(late / delivered),
        "orders_by_delay_bucket": {b["delay_bucket"]: b["delivered_orders"] for b in buckets},
        "monthly_late_rate": monthly_late_rate_summary(con),
    }


def monthly_late_rate_summary(con, min_delivered: int = 1000) -> dict:
    """Is lateness steady or does it come in spikes? Median month vs the worst months."""
    months = query_dicts(con, f"""
        select strftime(purchase_month, '%Y-%m') as month, delivered_orders, late_orders, late_rate
        from marts.mart_monthly_delivery
        where delivered_orders >= {min_delivered}
        order by late_rate desc
    """)
    rates = sorted(m["late_rate"] for m in months)
    middle = len(rates) // 2
    median = rates[middle] if len(rates) % 2 else (rates[middle - 1] + rates[middle]) / 2
    return {
        "months_compared": len(months),
        "min_delivered_orders_per_month": min_delivered,
        "median_monthly_late_rate": rounded(median),
        "worst_months": [{
            "month": m["month"],
            "late_rate": rounded(m["late_rate"]),
            "late_orders": int(m["late_orders"]),
            "delivered_orders": int(m["delivered_orders"]),
        } for m in months[:3]],
    }


# ------------------------------------------------------- 1. reviews (PRIMARY)
def review_group_stats(con, where: str) -> dict:
    """Mean review score, SD, count and negative-review share for a group of delivered orders."""
    neg = ", ".join(str(s) for s in NEGATIVE_REVIEW_SCORES)
    n, mean, sd, negative = query_one(con, f"""
        select count(review_score), avg(review_score), stddev_samp(review_score),
               count(*) filter (where review_score in ({neg}))
        from marts.fct_orders
        where is_delivered and has_review and {where}
    """)
    return {"reviewed_orders": n, "mean": mean, "sd": sd, "negative_reviews": negative}


def reviews_by_bucket(con) -> list[dict]:
    """Average review per delay bucket with a 95% CI on the mean."""
    rows = query_dicts(con, """
        select delay_bucket, count(review_score) as n, avg(review_score) as mean,
               stddev_samp(review_score) as sd,
               avg(case when review_score in (1, 2) then 1.0 else 0.0 end) as negative_share,
               avg(case when review_score = 5 then 1.0 else 0.0 end) as five_star_share
        from marts.fct_orders
        where is_delivered and has_review
        group by delay_bucket, delay_bucket_order
        order by delay_bucket_order
    """)
    return [{
        "delay_bucket": r["delay_bucket"],
        "reviewed_orders": int(r["n"]),
        "avg_review_score": rounded(r["mean"], 3),
        "avg_review_score_ci_95": rounded(mean_interval(r["mean"], r["sd"], r["n"]), 3),
        "share_negative_1_2_stars": rounded(r["negative_share"]),
        "share_5_stars": rounded(r["five_star_share"]),
    } for r in rows]


def within_state_review_gap(con) -> dict:
    """Robustness check: is the late-vs-not-late gap still there within each state?

    Late deliveries are more common in some states, and states could differ in
    how harshly customers rate. Comparing late vs not-late inside each state,
    then averaging (weighted by late reviews), removes that geographic effect.
    """
    rows = query_dicts(con, f"""
        select customer_state,
               avg(review_score) filter (where is_late)     as late_mean,
               avg(review_score) filter (where not is_late) as not_late_mean,
               count(review_score) filter (where is_late)     as late_n,
               count(review_score) filter (where not is_late) as not_late_n
        from marts.fct_orders
        where is_delivered and has_review
        group by customer_state
        having count(review_score) filter (where is_late) >= {MIN_STRATUM_REVIEWS}
           and count(review_score) filter (where not is_late) >= {MIN_STRATUM_REVIEWS}
    """)
    total_weight = sum(r["late_n"] for r in rows)
    weighted_gap = sum((r["late_mean"] - r["not_late_mean"]) * r["late_n"] for r in rows) / total_weight
    gaps = [r["late_mean"] - r["not_late_mean"] for r in rows]
    return {
        "states_compared": len(rows),
        "weighted_avg_gap_stars": rounded(weighted_gap, 3),
        "smallest_state_gap": rounded(max(gaps), 3),
        "largest_state_gap": rounded(min(gaps), 3),
        "states_where_late_rated_lower": sum(g < 0 for g in gaps),
        "method": f"Late minus not-late mean score within each customer state "
                  f"(states with >= {MIN_STRATUM_REVIEWS} reviews in both groups), weighted by late reviews.",
    }


def review_analysis(con) -> dict:
    """PRIMARY outcome: review score for late vs not-late deliveries."""
    late = review_group_stats(con, "is_late")
    not_late = review_group_stats(con, "not is_late")
    gap = mean_difference(late["mean"], late["sd"], late["reviewed_orders"],
                          not_late["mean"], not_late["sd"], not_late["reviewed_orders"])
    negative_gap = proportion_difference(late["negative_reviews"], late["reviewed_orders"],
                                         not_late["negative_reviews"], not_late["reviewed_orders"])
    return {
        "role": "PRIMARY outcome",
        "late": {
            "reviewed_orders": late["reviewed_orders"],
            "negative_reviews": late["negative_reviews"],
            "avg_review_score": rounded(late["mean"], 3),
            "share_negative_1_2_stars": rounded(late["negative_reviews"] / late["reviewed_orders"]),
        },
        "not_late": {
            "reviewed_orders": not_late["reviewed_orders"],
            "negative_reviews": not_late["negative_reviews"],
            "avg_review_score": rounded(not_late["mean"], 3),
            "share_negative_1_2_stars": rounded(not_late["negative_reviews"] / not_late["reviewed_orders"]),
        },
        "score_gap_late_minus_not_late": rounded(gap["difference"], 3),
        "score_gap_ci_95": rounded(gap["ci_95"], 3),
        "score_gap_p_value": gap["p_value"],
        "negative_share_gap": rounded(negative_gap["difference"]),
        "negative_share_gap_ci_95": rounded(negative_gap["ci_95"]),
        "by_delay_bucket": reviews_by_bucket(con),
        "within_state_check": within_state_review_gap(con),
        "note": "'Not late' = early or on the promised day. Delivered orders with a review only. "
                "Observational data: shows association, not proof of cause.",
    }


# ------------------------------------------------ 2. repeat purchase (SECONDARY)
def rate_with_ci(successes: int, n: int) -> dict:
    """A rate with its counts and 95% Wilson interval, so sample size is always visible."""
    return {
        "customers": n,
        "repeat_customers": successes,
        "repeat_rate": rounded(successes / n) if n else None,
        "repeat_rate_ci_95": rounded(wilson_interval(successes, n)),
    }


def repeat_comparison(con, window: str) -> dict:
    """Late vs not-late first order for one repeat definition ('all_time' or '180d')."""
    if window == "180d":
        base = "has_full_180d_window"
        repeated = "repeated_within_180d"
    else:
        base = "true"
        repeated = "has_repeat_purchase"
    late_n, late_rep, ok_n, ok_rep = query_one(con, f"""
        select count(*) filter (where first_order_is_late),
               count(*) filter (where first_order_is_late and {repeated}),
               count(*) filter (where not first_order_is_late),
               count(*) filter (where not first_order_is_late and {repeated})
        from marts.dim_customers
        where first_order_is_delivered and {base}
    """)
    diff = proportion_difference(late_rep, late_n, ok_rep, ok_n)
    return {
        "first_order_late": rate_with_ci(late_rep, late_n),
        "first_order_not_late": rate_with_ci(ok_rep, ok_n),
        "difference_late_minus_not_late": rounded(diff["difference"]),
        "difference_ci_95": rounded(diff["ci_95"]),
        "p_value": rounded(diff["p_value"]),
        "evidence": evidence_verdict(diff["ci_95"], diff["p_value"]),
    }


def evidence_verdict(ci_95: tuple[float, float], p_value: float) -> str:
    """Plain verdict that does not oversell borderline results.

    The CI (unpooled SE) and the z-test (pooled SE) are two standard normal
    approximations; when they disagree about 0 the result is on the edge.
    """
    ci_excludes_zero = not (ci_95[0] <= 0 <= ci_95[1])
    test_significant = p_value < 0.05
    if ci_excludes_zero and test_significant:
        return "statistically significant"
    if not ci_excludes_zero and not test_significant:
        return "not statistically significant"
    return "borderline (methods disagree at the 95% level)"


def repeat_by_bucket(con) -> list[dict]:
    """Repeat rate within 180 days by first-order delay bucket, with Wilson CIs."""
    rows = query_dicts(con, """
        select delay_bucket, customers_with_180d_window as n, repeat_180d_customers as k
        from marts.mart_customer_repeat order by delay_bucket_order
    """)
    return [{"delay_bucket": r["delay_bucket"], **rate_with_ci(int(r["k"]), int(r["n"]))} for r in rows]


def repeat_definition_check(con) -> dict:
    """Why same-day second orders are not counted as repeat purchases.

    Compares customers with ANY second order against the same count with
    same-day second orders removed (those are split baskets, not return visits).
    """
    any_second, same_day = query_one(con, """
        with numbered as (
            select customer_unique_id, purchased_at, customer_order_number
            from marts.fct_orders
        )
        select
            count(*),
            count(*) filter (where cast(second.purchased_at as date) = cast(first.purchased_at as date))
        from numbered as first
        inner join numbered as second
            on first.customer_unique_id = second.customer_unique_id
           and first.customer_order_number = 1
           and second.customer_order_number = 2
    """)
    without_same_day = any_second - same_day
    repeaters = query_one(con, "select count(*) filter (where has_repeat_purchase) from marts.dim_customers")[0]
    return {
        "customers_with_any_second_order": any_second,
        "second_order_on_same_day": same_day,
        "customers_without_same_day_second_order": without_same_day,
        "naive_count_higher_by": rounded(any_second / without_same_day - 1),
        "repeat_customers_full_definition": repeaters,
        "note": "Counting same-day second orders (split baskets) would overstate repeat buying by "
                "naive_count_higher_by. The full definition also drops canceled/unavailable orders and "
                "orders after the analysis end date.",
    }


def repeat_analysis(con) -> dict:
    """SECONDARY outcome: does a late first order make customers less likely to return?"""
    overall_n, overall_rep = query_one(con, """
        select count(*), count(*) filter (where repeated_within_180d)
        from marts.dim_customers where first_order_is_delivered and has_full_180d_window
    """)
    return {
        "role": "SECONDARY outcome",
        "overall_repeat_rate_180d": rate_with_ci(overall_rep, overall_n),
        "within_180_days": repeat_comparison(con, "180d"),
        "all_time": repeat_comparison(con, "all_time"),
        "by_first_order_delay_bucket_180d": repeat_by_bucket(con),
        "definition_check": repeat_definition_check(con),
        "note": "Customers whose first order was delivered. '180d' compares only customers observed for "
                ">= 180 days (fair, equal window) and is the main measure; 'all_time' favours early customers. "
                "Repeat = valid order on a later calendar day, up to the analysis end date.",
    }


# ------------------------------------------------- 3. where delays come from
def seller_significance_test(con, overall_late_rate: float) -> dict:
    """Sellers late significantly more often than average, among sellers with enough volume.

    For each seller with >= MIN_SELLER_ORDERS delivered orders: exact one-sided
    binomial test of their late count against the marketplace late rate, then
    Benjamini-Hochberg correction across all tested sellers.
    """
    sellers = query_dicts(con, f"""
        select seller_id, seller_state, delivered_orders, late_orders, late_rate
        from marts.mart_seller_delays
        where delivered_orders >= {MIN_SELLER_ORDERS}
    """)
    p_values = [binomial_upper_tail(int(s["late_orders"]), int(s["delivered_orders"]), overall_late_rate)
                for s in sellers]
    significant = benjamini_hochberg(p_values, FALSE_DISCOVERY_RATE)
    flagged = [dict(s, p_value=p) for s, p, sig in zip(sellers, p_values, significant) if sig]
    flagged.sort(key=lambda s: s["p_value"])

    totals = query_one(con, "select sum(delivered_orders), sum(late_orders) from marts.mart_seller_delays")
    flagged_delivered = sum(int(s["delivered_orders"]) for s in flagged)
    flagged_late = sum(int(s["late_orders"]) for s in flagged)
    return {
        "method": f"Exact one-sided binomial test vs the {overall_late_rate:.2%} average late rate, "
                  f"sellers with >= {MIN_SELLER_ORDERS} delivered orders, "
                  f"Benjamini-Hochberg false discovery rate {FALSE_DISCOVERY_RATE:.0%}.",
        "min_delivered_orders": MIN_SELLER_ORDERS,
        "sellers_tested": len(sellers),
        "sellers_significantly_late": len(flagged),
        "their_share_of_delivered_orders": rounded(flagged_delivered / totals[0]),
        "their_share_of_late_orders": rounded(flagged_late / totals[1]),
        "their_combined_late_rate": rounded(flagged_late / flagged_delivered) if flagged_delivered else None,
        "sellers": [{
            "seller_id": s["seller_id"],
            "seller_state": s["seller_state"],
            "delivered_orders": int(s["delivered_orders"]),
            "late_orders": int(s["late_orders"]),
            "late_rate": rounded(s["late_rate"]),
            "late_rate_ci_95": rounded(wilson_interval(int(s["late_orders"]), int(s["delivered_orders"]))),
            "p_value": float(f"{s['p_value']:.3g}"),
        } for s in flagged],
    }


def seller_analysis(con) -> dict:
    """Seller concentration of late deliveries, with a fair size baseline."""
    delivered, late = query_one(con, "select sum(delivered_orders), sum(late_orders) from marts.mart_seller_delays")
    overall_late_rate = late / delivered
    top_count, top_late_share, top_delivered_share = query_one(con, """
        select count(*), sum(share_of_all_late_orders), sum(share_of_all_delivered_orders)
        from marts.mart_seller_delays where is_top_10pct_by_late_orders
    """)
    return {
        "unit": "(order, seller) pairs - a late multi-seller order counts for each seller",
        "sellers_with_deliveries": query_one(con, "select count(*) from marts.mart_seller_delays")[0],
        "average_late_rate": rounded(overall_late_rate),
        "top_10pct_by_late_count": {
            "sellers": top_count,
            "share_of_late_orders": rounded(top_late_share),
            "share_of_delivered_orders": rounded(top_delivered_share),
            "note": "Mostly a size effect: the sellers with the most late orders are also the biggest sellers.",
        },
        "significantly_late_sellers": seller_significance_test(con, overall_late_rate),
    }


def state_ranking(con, role: str, limit: int = 5) -> list[dict]:
    """States with the highest late rate (min volume), with Wilson CIs."""
    rows = query_dicts(con, f"""
        select state, delivered_orders, late_orders, late_rate, avg_review_score
        from marts.mart_state_delays
        where state_role = '{role}' and delivered_orders >= {MIN_STATE_ORDERS}
        order by late_rate desc
        limit {limit}
    """)
    return [{
        "state": r["state"],
        "delivered_orders": int(r["delivered_orders"]),
        "late_orders": int(r["late_orders"]),
        "late_rate": rounded(r["late_rate"]),
        "late_rate_ci_95": rounded(wilson_interval(int(r["late_orders"]), int(r["delivered_orders"]))),
        "avg_review_score": rounded(r["avg_review_score"], 3),
    } for r in rows]


def state_analysis(con) -> dict:
    """Top states by late rate, as destination (customer) and origin (seller)."""
    return {
        "min_delivered_orders": MIN_STATE_ORDERS,
        "top_customer_states_by_late_rate": state_ranking(con, "customer"),
        "top_seller_states_by_late_rate": state_ranking(con, "seller"),
    }


# ------------------------------------------------------------------- cohorts
def cohort_analysis(con) -> dict:
    """Monthly cohort retention table plus size-weighted averages."""
    rows = query_dicts(con, """
        select strftime(cohort_month, '%Y-%m') as cohort, months_since_first as m,
               cohort_size, active_customers
        from marts.mart_monthly_cohorts
    """)
    checkpoints = [1, 2, 3, 6, 12]
    table = {}
    for r in rows:
        entry = table.setdefault(r["cohort"], {"cohort_size": int(r["cohort_size"])})
        if r["m"] in checkpoints:
            entry[f"month_{r['m']}"] = rounded(r["active_customers"] / r["cohort_size"])

    weighted = {}
    for m in checkpoints:
        observed = [r for r in rows if r["m"] == m]
        weighted[f"month_{m}"] = rounded(
            sum(r["active_customers"] for r in observed) / sum(r["cohort_size"] for r in observed)
        )
    return {
        "definition": "Share of each first-purchase-month cohort making a valid purchase N months later.",
        "weighted_avg_retention": weighted,
        "cohorts": table,
        "note": "2016 cohorts are tiny (platform launch). Missing months = not yet observable by the analysis end date.",
    }


# -------------------------------------------------- 4. review cost ESTIMATE
def average_repeat_order_value(con) -> float:
    """Average value of the first repeat purchase (the order actually at stake)."""
    return query_one(con, """
        select avg(o.order_value)
        from marts.fct_orders as o
        inner join marts.dim_customers as c
            on o.customer_unique_id = c.customer_unique_id
           and o.purchased_at = c.second_purchase_at
        where o.is_valid_purchase
    """)[0]


def review_cost_estimate(con, reviews: dict, repeat: dict) -> dict:
    """ESTIMATE of what late-driven poor reviews cost, split into what we can and cannot measure."""
    late, not_late = reviews["late"], reviews["not_late"]

    # (a) extra negative reviews: late orders' negative share above the not-late baseline
    late_negative_share = late["negative_reviews"] / late["reviewed_orders"]
    not_late_negative_share = not_late["negative_reviews"] / not_late["reviewed_orders"]
    extra_negative_reviews = late["reviewed_orders"] * (late_negative_share - not_late_negative_share)

    # (b) platform rating if late orders had been rated like not-late orders
    actual_rating, not_late_rating = query_one(con, """
        select avg(review_score), avg(review_score) filter (where not is_late)
        from marts.fct_orders where is_delivered and has_review
    """)

    # (c) money exposed: value of late orders that received a negative review
    late_negative_gmv = query_one(con, """
        select count(*), sum(order_value) from marts.fct_orders
        where is_late and review_score in (1, 2)
    """)

    # (d) the one money channel we can measure: lost repeat purchases
    comparison = repeat["within_180_days"]
    late_group, ok_group = comparison["first_order_late"], comparison["first_order_not_late"]
    gap = proportion_difference(ok_group["repeat_customers"], ok_group["customers"],
                                late_group["repeat_customers"], late_group["customers"])
    late_first_customers = query_one(con, """
        select count(*) from marts.dim_customers where first_order_is_delivered and first_order_is_late
    """)[0]
    rate_gap = gap["difference"]
    gap_low, gap_high = gap["ci_95"]
    repeat_value = average_repeat_order_value(con)
    lost_customers = late_first_customers * rate_gap

    return {
        "label": "ESTIMATE - not a measured loss. Read the assumptions.",
        "extra_negative_reviews_from_lateness": {
            "value": round(extra_negative_reviews),
            "calculation": f"{late['reviewed_orders']:,} reviewed late orders x "
                           f"({late_negative_share:.4f} - {not_late_negative_share:.4f}) "
                           "excess share of 1-2 star reviews",
        },
        "platform_rating": {
            "actual_avg_rating_delivered_orders": rounded(actual_rating, 3),
            "if_late_orders_rated_like_on_time": rounded(not_late_rating, 3),
            "rating_points_lost": rounded(not_late_rating - actual_rating, 3),
        },
        "gmv_of_late_orders_with_negative_review_brl": {
            "orders": late_negative_gmv[0],
            "value": rounded(float(late_negative_gmv[1]), 2),
            "meaning": "Sales exposed to a bad late experience - an exposure figure, NOT revenue lost.",
        },
        "lost_repeat_revenue_brl": {
            "point_estimate": rounded(lost_customers * repeat_value, 2),
            "range_from_95_ci": [rounded(late_first_customers * gap_low * repeat_value, 2),
                                 rounded(late_first_customers * gap_high * repeat_value, 2)],
            "customers_with_late_first_order": late_first_customers,
            "repeat_rate_gap_used": rounded(rate_gap),
            "avg_repeat_order_value_brl": rounded(float(repeat_value), 2),
            "evidence_for_repeat_gap": comparison["evidence"],
        },
        "assumptions": [
            "Negative review = 1 or 2 stars. Baseline = delivered orders that arrived early or on the promised day.",
            "All excess negative reviews on late orders are attributed to lateness (other causes, like product "
            "quality, are assumed equal between late and not-late orders).",
            "Lost repeat revenue: late-first-order customers would have repeated at the not-late 180-day rate; "
            "each lost repeat customer = one order at the average first-repeat order value. "
            "The 180-day gap is applied to all late-first-order customers.",
            "The repeat gap itself is weak evidence (see evidence_for_repeat_gap); the true lost repeat "
            "revenue may be close to zero.",
            "NOT estimated: the effect of lower ratings on new-customer conversion and seller reputation. "
            "That is probably the larger cost, but this dataset has no traffic or conversion data to measure it.",
        ],
    }


# ------------------------------------------------------------------ headline
def headline_sentences(delivery: dict, reviews: dict, repeat: dict, sellers: dict, cost: dict) -> list[str]:
    """Plain-language findings generated from the numbers (no hand-typed figures)."""
    gap_low, gap_high = reviews["score_gap_ci_95"]
    rep = repeat["within_180_days"]
    sig_sellers = sellers["significantly_late_sellers"]
    lost = cost["lost_repeat_revenue_brl"]
    return [
        f"{delivery['late_rate']:.1%} of delivered orders arrived after the promised date "
        f"({delivery['late_orders']:,} of {delivery['delivered_orders']:,}).",
        f"Late orders average {reviews['late']['avg_review_score']:.2f} stars vs "
        f"{reviews['not_late']['avg_review_score']:.2f} for on-time orders: "
        f"{-reviews['score_gap_late_minus_not_late']:.2f} fewer stars (95% CI {-gap_high:.2f} to {-gap_low:.2f}).",
        f"{reviews['late']['share_negative_1_2_stars']:.1%} of late orders get a 1-2 star review vs "
        f"{reviews['not_late']['share_negative_1_2_stars']:.1%} of on-time orders.",
        f"The gap holds within states: {reviews['within_state_check']['weighted_avg_gap_stars']:+.2f} stars on average "
        f"across {reviews['within_state_check']['states_compared']} states.",
        f"Repeat purchase is rare for everyone: within 180 days, "
        f"{rep['first_order_not_late']['repeat_rate']:.1%} of customers with an on-time first order bought again "
        f"(n={rep['first_order_not_late']['customers']:,}) vs {rep['first_order_late']['repeat_rate']:.1%} after a "
        f"late first order (n={rep['first_order_late']['customers']:,}); difference "
        f"{rep['difference_late_minus_not_late'] * 100:+.2f} percentage points "
        f"(95% CI {rep['difference_ci_95'][0] * 100:+.2f} to {rep['difference_ci_95'][1] * 100:+.2f}, "
        f"p = {rep['p_value']:.3f}): {rep['evidence']}.",
        f"{sig_sellers['sellers_significantly_late']} of {sig_sellers['sellers_tested']} sellers with "
        f">= {sig_sellers['min_delivered_orders']} orders are late significantly more often than the "
        f"{sellers['average_late_rate']:.1%} average; they handle {sig_sellers['their_share_of_delivered_orders']:.1%} "
        f"of deliveries but {sig_sellers['their_share_of_late_orders']:.1%} of late ones.",
        f"ESTIMATE: lateness added about {cost['extra_negative_reviews_from_lateness']['value']:,} negative reviews and "
        f"cost {cost['platform_rating']['rating_points_lost']:.2f} points of average rating; measurable lost repeat "
        f"revenue is about BRL {lost['point_estimate']:,.0f} "
        f"(95% CI BRL {lost['range_from_95_ci'][0]:,.0f} to {lost['range_from_95_ci'][1]:,.0f}).",
    ]


# ---------------------------------------------------------------------- main
def load_previous_pipeline_section(results_path: Path = RESULTS_PATH) -> dict | None:
    """Keep the pipeline runtime from the last full run (written by run_pipeline.py)."""
    if results_path.exists():
        return json.loads(results_path.read_text(encoding="utf-8")).get("pipeline")
    return None


def definitions() -> dict:
    """The definitions every number depends on."""
    return {
        "late": "Delivered after the promised (estimated) delivery date, in calendar days.",
        "not_late": "Delivered early or on the promised day.",
        "delivered": "Order status 'delivered' with a recorded delivery date.",
        "customer": "customer_unique_id (Olist issues a new customer_id per order).",
        "repeat_purchase": "A non-canceled, non-unavailable order on a later calendar day than the first order.",
        "negative_review": "1 or 2 stars.",
        "analysis_end_date": "2018-08-31 (Sept-Oct 2018 hold only 20 orders).",
        "currency": "BRL (Brazilian real). Order value = item prices + freight.",
    }


def run_analysis(db_path: Path = DB_PATH, results_path: Path = RESULTS_PATH) -> dict:
    """Compute all metrics and write results.json. Returns the results dict."""
    with duckdb.connect(str(db_path), read_only=True) as con:
        delivery = delivery_summary(con)
        reviews = review_analysis(con)
        repeat = repeat_analysis(con)
        sellers = seller_analysis(con)
        cost = review_cost_estimate(con, reviews, repeat)
        results = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "headline": headline_sentences(delivery, reviews, repeat, sellers, cost),
            "definitions": definitions(),
            "dataset": dataset_counts(con),
            "data_quality": data_quality_summary(con),
            "delivery": delivery,
            "reviews": reviews,
            "repeat_purchase": repeat,
            "sellers": sellers,
            "states": state_analysis(con),
            "cohorts": cohort_analysis(con),
            "review_cost_estimate": cost,
        }
    previous_pipeline = load_previous_pipeline_section(results_path)
    if previous_pipeline:
        results["pipeline"] = previous_pipeline

    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return results


if __name__ == "__main__":
    output = run_analysis()
    print("\n".join(f"- {line}" for line in output["headline"]))
