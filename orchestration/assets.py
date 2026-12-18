"""Dagster assets for the pipeline:

    raw tables (ingestion) -> dbt models + tests -> analysis results -> app parquet files

Each asset is a thin wrapper around a plain Python function, so the same code
runs from the Dagster UI, from run_pipeline.py and from tests.
"""

from pathlib import Path

from dagster import (
    AssetExecutionContext,
    AssetKey,
    AssetSpec,
    MaterializeResult,
    asset,
    multi_asset,
)
from dagster_dbt import DbtCliResource, dbt_assets, get_asset_key_for_model

from analysis.export_app_data import export_all
from analysis.run_analysis import run_analysis
from ingestion.load_raw import SOURCE_FILES, load_all
from orchestration.project import olist_dbt_project

# ------------------------------------------------------------------ ingestion
# One asset per raw table. The keys ["raw", <table>] match how dagster-dbt
# names dbt sources, so Dagster links each raw table to the staging model
# that reads it without any extra wiring.
RAW_TABLE_SPECS = [
    AssetSpec(
        key=AssetKey(["raw", table]),
        group_name="ingestion",
        description=f"Raw copy of {file_name}, loaded as text into the DuckDB raw schema.",
    )
    for file_name, table in SOURCE_FILES.items()
]


@multi_asset(specs=RAW_TABLE_SPECS)
def raw_olist_tables(context: AssetExecutionContext):
    """Load all nine Olist CSVs into DuckDB (replaces the tables on every run)."""
    row_counts = load_all()
    for table, rows in row_counts.items():
        context.log.info(f"raw.{table}: {rows:,} rows")
        yield MaterializeResult(asset_key=AssetKey(["raw", table]), metadata={"row_count": rows})


# ------------------------------------------------------------------------ dbt
@dbt_assets(manifest=olist_dbt_project.manifest_path, project=olist_dbt_project)
def olist_dbt_models(context: AssetExecutionContext, dbt: DbtCliResource):
    """Run `dbt build`: every model plus its tests (tests show up as asset checks).

    target_path is fixed to dbt_project/target so run_results.json lands in the
    same place as a manual `dbt build`; the analysis reads test results there.
    """
    yield from dbt.cli(["build"], context=context, target_path=Path("target")).stream()


def mart_key(model_name: str) -> AssetKey:
    """Asset key of a dbt model, used to declare dependencies on it."""
    return get_asset_key_for_model([olist_dbt_models], model_name)


ANALYSIS_INPUTS = [
    "fct_orders",
    "dim_customers",
    "dim_sellers",
    "mart_delay_vs_review",
    "mart_customer_repeat",
    "mart_seller_delays",
    "mart_state_delays",
    "mart_monthly_cohorts",
    "mart_monthly_delivery",
]


# ------------------------------------------------------------------- analysis
@asset(
    group_name="analysis",
    deps=[mart_key(name) for name in ANALYSIS_INPUTS],
    description="Headline metrics written to analysis/outputs/results.json.",
)
def analysis_results() -> MaterializeResult:
    """Compute the headline metrics used in the README."""
    results = run_analysis()
    return MaterializeResult(metadata={
        "total_orders": results["dataset"]["total_orders"],
        "dbt_tests_run": results["data_quality"]["tests_run"],
        "dbt_tests_warned": results["data_quality"]["tests_warned"],
    })


# ------------------------------------------------------------------------ app
@asset(
    group_name="app",
    deps=[analysis_results] + [mart_key(name) for name in ANALYSIS_INPUTS],
    description="Small parquet files in app/data/ that the deployed Streamlit app reads.",
)
def app_parquet_files() -> MaterializeResult:
    """Export dashboard tables to app/data/*.parquet."""
    written = export_all()
    return MaterializeResult(metadata={name: rows for name, rows in written.items()})
