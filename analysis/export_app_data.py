"""Export small, dashboard-ready tables from the warehouse to app/data/*.parquet.

The deployed Streamlit app reads only these files, so it needs no DuckDB
warehouse, no dbt and no raw data. Every export is aggregated (or a short
list), so each file stays far below the 50 MB limit.

Two kinds of tables:
  - marts, exported as-is from DuckDB
  - tables taken from analysis/outputs/results.json, so the dashboard shows
    exactly the numbers in the README (it never recomputes statistics)

Run from the project root, after run_analysis.py:
    python analysis/export_app_data.py
"""

import json
from pathlib import Path

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "warehouse" / "olist.duckdb"
APP_DATA_DIR = PROJECT_ROOT / "app" / "data"
DBT_TARGET = PROJECT_ROOT / "dbt_project" / "target"
RESULTS_PATH = PROJECT_ROOT / "analysis" / "outputs" / "results.json"

# marts exported as-is (all are aggregated and small)
MART_TABLES = [
    "mart_delay_vs_review",
    "mart_customer_repeat",
    "mart_seller_delays",
    "mart_state_delays",
    "mart_monthly_cohorts",
    "mart_monthly_delivery",
]


# ----------------------------------------------------------------- marts
def export_marts(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    """Read each mart from DuckDB. Returns {file_name: dataframe}."""
    return {f"{table}.parquet": con.execute(f"select * from marts.{table}").df() for table in MART_TABLES}


# ----------------------------------------------------------- data quality
def build_data_quality_table(results: dict, target_dir: Path = DBT_TARGET) -> pd.DataFrame:
    """One row per dbt test from the latest build, with true flagged-row counts from results.json."""
    run_results = json.loads((target_dir / "run_results.json").read_text(encoding="utf-8"))
    manifest = json.loads((target_dir / "manifest.json").read_text(encoding="utf-8"))
    flagged = results["data_quality"]["flagged_tests"]

    rows = []
    for result in run_results["results"]:
        node_id = result["unique_id"]
        if not node_id.startswith("test."):
            continue
        node = manifest["nodes"][node_id]
        rows.append({
            "test_name": node["name"],
            "model": node.get("attached_node", "").split(".")[-1],
            "column": node.get("column_name"),
            "severity": node["config"]["severity"].lower(),
            "status": result["status"],
            "rows_flagged": flagged.get(node["name"], {}).get("rows_flagged", 0),
        })
    return pd.DataFrame(rows)


# ------------------------------------------------------ results.json tables
def build_kpis(results: dict) -> pd.DataFrame:
    """Flat key -> value table of every headline number the dashboard shows."""
    reviews, repeat = results["reviews"], results["repeat_purchase"]["within_180_days"]
    sellers = results["sellers"]["significantly_late_sellers"]
    cost = results["review_cost_estimate"]
    quality = results["data_quality"]
    numbers = {
        "total_orders": results["dataset"]["total_orders"],
        "total_customers": results["dataset"]["total_customers"],
        "total_sellers": results["dataset"]["total_sellers"],
        "raw_rows_processed": results["dataset"]["raw_rows_processed"],
        "pipeline_runtime_seconds": results.get("pipeline", {}).get("runtime_seconds"),
        "tests_run": quality["tests_run"],
        "tests_passed": quality["tests_passed"],
        "tests_warned": quality["tests_warned"],
        "tests_failed": quality["tests_failed"],
        "rows_flagged_total": quality["rows_flagged_total"],
        "delivered_orders": results["delivery"]["delivered_orders"],
        "late_orders": results["delivery"]["late_orders"],
        "late_rate": results["delivery"]["late_rate"],
        "late_avg_review": reviews["late"]["avg_review_score"],
        "not_late_avg_review": reviews["not_late"]["avg_review_score"],
        "review_gap": reviews["score_gap_late_minus_not_late"],
        "review_gap_ci_low": reviews["score_gap_ci_95"][0],
        "review_gap_ci_high": reviews["score_gap_ci_95"][1],
        "late_negative_share": reviews["late"]["share_negative_1_2_stars"],
        "not_late_negative_share": reviews["not_late"]["share_negative_1_2_stars"],
        "within_state_gap": reviews["within_state_check"]["weighted_avg_gap_stars"],
        "within_state_states": reviews["within_state_check"]["states_compared"],
        "repeat_rate_late_180d": repeat["first_order_late"]["repeat_rate"],
        "repeat_rate_not_late_180d": repeat["first_order_not_late"]["repeat_rate"],
        "repeat_gap_180d": repeat["difference_late_minus_not_late"],
        "repeat_gap_ci_low": repeat["difference_ci_95"][0],
        "repeat_gap_ci_high": repeat["difference_ci_95"][1],
        "repeat_p_value": repeat["p_value"],
        "seller_average_late_rate": results["sellers"]["average_late_rate"],
        "sellers_tested": sellers["sellers_tested"],
        "sellers_significantly_late": sellers["sellers_significantly_late"],
        "sig_sellers_share_delivered": sellers["their_share_of_delivered_orders"],
        "sig_sellers_share_late": sellers["their_share_of_late_orders"],
        "min_seller_orders": sellers["min_delivered_orders"],
        "extra_negative_reviews": cost["extra_negative_reviews_from_lateness"]["value"],
        "actual_rating": cost["platform_rating"]["actual_avg_rating_delivered_orders"],
        "counterfactual_rating": cost["platform_rating"]["if_late_orders_rated_like_on_time"],
        "rating_points_lost": cost["platform_rating"]["rating_points_lost"],
        "late_negative_gmv": cost["gmv_of_late_orders_with_negative_review_brl"]["value"],
        "lost_repeat_revenue": cost["lost_repeat_revenue_brl"]["point_estimate"],
        "lost_repeat_revenue_low": cost["lost_repeat_revenue_brl"]["range_from_95_ci"][0],
        "lost_repeat_revenue_high": cost["lost_repeat_revenue_brl"]["range_from_95_ci"][1],
        "cohort_month_1_retention": results["cohorts"]["weighted_avg_retention"]["month_1"],
        "cohort_month_6_retention": results["cohorts"]["weighted_avg_retention"]["month_6"],
    }
    texts = {
        "repeat_evidence": repeat["evidence"],
        "generated_at": results["generated_at"],
        "first_order_date": results["dataset"]["first_order_date"],
        "last_order_date": results["dataset"]["last_order_date"],
    }
    rows = [{"key": k, "value": float(v) if v is not None else None, "text": None} for k, v in numbers.items()]
    rows += [{"key": k, "value": None, "text": str(v)} for k, v in texts.items()]
    return pd.DataFrame(rows)


def build_headline(results: dict) -> pd.DataFrame:
    """The plain-language findings, in order."""
    return pd.DataFrame({"position": range(1, len(results["headline"]) + 1), "sentence": results["headline"]})


def build_review_by_bucket(results: dict) -> pd.DataFrame:
    """Average review per delay bucket with its 95% CI."""
    rows = []
    for order, b in enumerate(results["reviews"]["by_delay_bucket"], start=1):
        rows.append({
            "delay_bucket": b["delay_bucket"],
            "delay_bucket_order": order,
            "is_late": order > 2,  # buckets 1-2 are early / on time
            "reviewed_orders": b["reviewed_orders"],
            "avg_review_score": b["avg_review_score"],
            "ci_low": b["avg_review_score_ci_95"][0],
            "ci_high": b["avg_review_score_ci_95"][1],
            "share_negative": b["share_negative_1_2_stars"],
            "share_5_stars": b["share_5_stars"],
        })
    return pd.DataFrame(rows)


def build_repeat_rates(results: dict) -> pd.DataFrame:
    """180-day repeat rates with Wilson 95% CIs: late vs not-late, and by delay bucket."""
    repeat = results["repeat_purchase"]
    groups = [
        ("group", "On time or early", False, repeat["within_180_days"]["first_order_not_late"]),
        ("group", "Late", True, repeat["within_180_days"]["first_order_late"]),
    ]
    for order, b in enumerate(repeat["by_first_order_delay_bucket_180d"], start=1):
        groups.append(("bucket", b["delay_bucket"], order > 2, b))

    return pd.DataFrame([{
        "level": level,
        "label": label,
        "is_late": is_late,
        "customers": stats["customers"],
        "repeat_customers": stats["repeat_customers"],
        "repeat_rate": stats["repeat_rate"],
        "ci_low": stats["repeat_rate_ci_95"][0],
        "ci_high": stats["repeat_rate_ci_95"][1],
    } for level, label, is_late, stats in groups])


def build_significant_sellers(results: dict) -> pd.DataFrame:
    """Sellers late significantly more often than average (after BH correction)."""
    rows = [{
        "seller_id": s["seller_id"],
        "seller_state": s["seller_state"],
        "delivered_orders": s["delivered_orders"],
        "late_orders": s["late_orders"],
        "late_rate": s["late_rate"],
        "ci_low": s["late_rate_ci_95"][0],
        "ci_high": s["late_rate_ci_95"][1],
        "p_value": s["p_value"],
    } for s in results["sellers"]["significantly_late_sellers"]["sellers"]]
    return pd.DataFrame(rows)


# -------------------------------------------------------------------- main
def export_all(db_path: Path = DB_PATH, out_dir: Path = APP_DATA_DIR) -> dict[str, int]:
    """Export every dashboard table. Returns {file_name: rows}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))

    with duckdb.connect(str(db_path), read_only=True) as con:
        tables = export_marts(con)
    tables["data_quality_tests.parquet"] = build_data_quality_table(results)
    tables["kpis.parquet"] = build_kpis(results)
    tables["headline.parquet"] = build_headline(results)
    tables["review_by_bucket.parquet"] = build_review_by_bucket(results)
    tables["repeat_rates.parquet"] = build_repeat_rates(results)
    tables["significant_sellers.parquet"] = build_significant_sellers(results)

    for file_name, df in tables.items():
        df.to_parquet(out_dir / file_name, index=False)
    return {file_name: len(df) for file_name, df in tables.items()}


if __name__ == "__main__":
    for file_name, rows in export_all().items():
        size_kb = (APP_DATA_DIR / file_name).stat().st_size / 1024
        print(f"{file_name:<32}{rows:>8,} rows {size_kb:>9.1f} KB")
