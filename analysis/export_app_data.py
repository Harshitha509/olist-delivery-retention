"""Export small, dashboard-ready tables from the warehouse to app/data/*.parquet.

The deployed Streamlit app reads only these files, so it needs no DuckDB
warehouse, no dbt and no raw data. Every export is an aggregated mart (or a
small summary), so each file stays far below the 50 MB limit.

Run from the project root:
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

# marts exported as-is (all are aggregated and small)
MART_TABLES = [
    "mart_delay_vs_review",
    "mart_customer_repeat",
    "mart_seller_delays",
    "mart_state_delays",
    "mart_monthly_cohorts",
]


def export_marts(con: duckdb.DuckDBPyConnection, out_dir: Path) -> dict[str, int]:
    """Write each mart to <out_dir>/<mart>.parquet. Returns {file_name: rows}."""
    written = {}
    for table in MART_TABLES:
        df = con.execute(f"select * from marts.{table}").df()
        df.to_parquet(out_dir / f"{table}.parquet", index=False)
        written[f"{table}.parquet"] = len(df)
    return written


def build_data_quality_table(target_dir: Path = DBT_TARGET) -> pd.DataFrame:
    """One row per dbt test from the latest run: model, test, severity, status, failures."""
    run_results = json.loads((target_dir / "run_results.json").read_text(encoding="utf-8"))
    manifest = json.loads((target_dir / "manifest.json").read_text(encoding="utf-8"))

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
            "failures": result["failures"] or 0,
        })
    return pd.DataFrame(rows)


def export_all(db_path: Path = DB_PATH, out_dir: Path = APP_DATA_DIR) -> dict[str, int]:
    """Export every dashboard table. Returns {file_name: rows}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_path), read_only=True) as con:
        written = export_marts(con, out_dir)

    data_quality = build_data_quality_table()
    data_quality.to_parquet(out_dir / "data_quality_tests.parquet", index=False)
    written["data_quality_tests.parquet"] = len(data_quality)
    return written


if __name__ == "__main__":
    for file_name, rows in export_all().items():
        size_kb = (APP_DATA_DIR / file_name).stat().st_size / 1024
        print(f"{file_name:<32}{rows:>8,} rows {size_kb:>9.1f} KB")
