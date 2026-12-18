"""Load the nine Olist CSV files into the `raw` schema of the DuckDB warehouse.

Design choices:
- Every column is loaded as text (VARCHAR). The raw layer is a faithful copy of
  the source files; casting to proper types happens in the dbt staging models,
  where it is visible and tested. This also keeps zip code prefixes like "01037"
  from losing their leading zero.
- Idempotent: each table is rebuilt with CREATE OR REPLACE, so re-running the
  script gives the same result instead of duplicating rows.
- Two metadata columns are added to every table: `_source_file` and `_loaded_at`.

Run from the project root:
    python ingestion/load_raw.py
"""

from datetime import datetime, timezone
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DB_PATH = PROJECT_ROOT / "warehouse" / "olist.duckdb"
RAW_SCHEMA = "raw"

# CSV file name -> table name in the raw schema.
SOURCE_FILES = {
    "olist_customers_dataset.csv": "customers",
    "olist_geolocation_dataset.csv": "geolocation",
    "olist_order_items_dataset.csv": "order_items",
    "olist_order_payments_dataset.csv": "order_payments",
    "olist_order_reviews_dataset.csv": "order_reviews",
    "olist_orders_dataset.csv": "orders",
    "olist_products_dataset.csv": "products",
    "olist_sellers_dataset.csv": "sellers",
    "product_category_name_translation.csv": "product_category_name_translation",
}


def check_files_exist(raw_dir: Path) -> None:
    """Fail early with a clear message if any expected CSV is missing."""
    missing = [name for name in SOURCE_FILES if not (raw_dir / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing {len(missing)} file(s) in {raw_dir}: {', '.join(missing)}. "
            "Download the Kaggle dataset 'olistbr/brazilian-ecommerce' into data/raw/."
        )


def load_csv(con: duckdb.DuckDBPyConnection, csv_path: Path, table: str, loaded_at: str) -> int:
    """Replace one raw table with the contents of one CSV file. Returns the row count."""
    con.execute(
        f"""
        CREATE OR REPLACE TABLE {RAW_SCHEMA}.{table} AS
        SELECT
            *,
            ? AS _source_file,
            CAST(? AS TIMESTAMP) AS _loaded_at
        FROM read_csv(?, header = true, all_varchar = true)
        """,
        [csv_path.name, loaded_at, str(csv_path)],
    )
    return con.execute(f"SELECT COUNT(*) FROM {RAW_SCHEMA}.{table}").fetchone()[0]


def load_all(raw_dir: Path = DEFAULT_RAW_DIR, db_path: Path = DEFAULT_DB_PATH) -> dict[str, int]:
    """Load every source CSV into the raw schema. Returns {table_name: row_count}."""
    check_files_exist(raw_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    loaded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    row_counts = {}
    with duckdb.connect(str(db_path)) as con:
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {RAW_SCHEMA}")
        for file_name, table in SOURCE_FILES.items():
            row_counts[table] = load_csv(con, raw_dir / file_name, table, loaded_at)
    return row_counts


def print_summary(row_counts: dict[str, int]) -> None:
    """Print a small table of row counts per raw table."""
    print(f"{'table':<38}{'rows':>12}")
    print("-" * 50)
    for table, rows in row_counts.items():
        print(f"{RAW_SCHEMA + '.' + table:<38}{rows:>12,}")
    print("-" * 50)
    print(f"{'total':<38}{sum(row_counts.values()):>12,}")


if __name__ == "__main__":
    counts = load_all()
    print_summary(counts)
