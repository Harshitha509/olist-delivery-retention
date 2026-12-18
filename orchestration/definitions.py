"""Dagster entry point. Launch the UI from the project root with:

    dagster dev -m orchestration.definitions
"""

from dagster import AssetSelection, Definitions, define_asset_job
from dagster_dbt import DbtCliResource

from orchestration.project import olist_dbt_project, prepare_dbt_project

# must run before assets.py is imported: the dbt assets are built from manifest.json
prepare_dbt_project()

from orchestration.assets import (  # noqa: E402
    analysis_results,
    app_parquet_files,
    olist_dbt_models,
    raw_olist_tables,
)

full_pipeline_job = define_asset_job(
    name="full_pipeline",
    selection=AssetSelection.all(),
    description="Ingest CSVs -> dbt build -> analysis -> parquet export.",
)

defs = Definitions(
    assets=[raw_olist_tables, olist_dbt_models, analysis_results, app_parquet_files],
    jobs=[full_pipeline_job],
    resources={"dbt": DbtCliResource(project_dir=olist_dbt_project)},
)
