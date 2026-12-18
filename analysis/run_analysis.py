"""Compute the headline metrics and write them to analysis/outputs/results.json.

Every number quoted in the README must come from this file's output.

STATUS: starting version for Step 4 (orchestration). It records the basic
dataset counts and dbt test summary. The full analysis (reviews vs delay,
repeat rates with confidence intervals, seller outliers, cohorts and the
review-cost estimate) is added in Step 5.

Run from the project root:
    python analysis/run_analysis.py
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "warehouse" / "olist.duckdb"
DBT_RUN_RESULTS = PROJECT_ROOT / "dbt_project" / "target" / "run_results.json"
RESULTS_PATH = PROJECT_ROOT / "analysis" / "outputs" / "results.json"

RAW_TABLES = [
    "customers", "geolocation", "order_items", "order_payments", "order_reviews",
    "orders", "products", "sellers", "product_category_name_translation",
]


def dataset_counts(con: duckdb.DuckDBPyConnection) -> dict:
    """Headline counts: orders, real customers, sellers and raw rows ingested."""
    raw_rows = {t: con.execute(f"select count(*) from raw.{t}").fetchone()[0] for t in RAW_TABLES}
    return {
        "total_orders": con.execute("select count(*) from marts.fct_orders").fetchone()[0],
        "total_customers": con.execute("select count(*) from marts.dim_customers").fetchone()[0],
        "total_sellers": con.execute("select count(*) from marts.dim_sellers").fetchone()[0],
        "raw_rows_processed": sum(raw_rows.values()),
        "raw_rows_by_table": raw_rows,
    }


def dbt_test_summary(run_results_path: Path = DBT_RUN_RESULTS) -> dict:
    """Summarise the tests from the most recent `dbt build`."""
    run_results = json.loads(run_results_path.read_text(encoding="utf-8"))
    tests = [r for r in run_results["results"] if r["unique_id"].startswith("test.")]
    flagged = [t for t in tests if t["status"] in ("warn", "fail", "error")]
    return {
        "tests_run": len(tests),
        "tests_passed": sum(t["status"] == "pass" for t in tests),
        "tests_warned": sum(t["status"] == "warn" for t in tests),
        "tests_failed": sum(t["status"] in ("fail", "error") for t in tests),
        # Sum of dbt's failure counts. NOT a row count: unique/accepted_values
        # tests count distinct failing values (see docs/data_quality.md).
        # True flagged-row counts are added in Step 5.
        "dbt_failure_count_total": sum(t["failures"] or 0 for t in flagged),
        "flagged_tests": {t["unique_id"].split(".")[2]: t["failures"] for t in flagged},
    }


def load_previous_pipeline_section(results_path: Path = RESULTS_PATH) -> dict | None:
    """Keep the pipeline runtime from the last full run (written by run_pipeline.py)."""
    if results_path.exists():
        return json.loads(results_path.read_text(encoding="utf-8")).get("pipeline")
    return None


def run_analysis(db_path: Path = DB_PATH, results_path: Path = RESULTS_PATH) -> dict:
    """Compute all metrics and write results.json. Returns the results dict."""
    with duckdb.connect(str(db_path), read_only=True) as con:
        results = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "dataset": dataset_counts(con),
            "data_quality": dbt_test_summary(),
        }
    previous_pipeline = load_previous_pipeline_section(results_path)
    if previous_pipeline:
        results["pipeline"] = previous_pipeline

    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return results


if __name__ == "__main__":
    output = run_analysis()
    print(json.dumps(output, indent=2, default=str))
