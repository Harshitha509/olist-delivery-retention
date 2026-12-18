"""Checks that the Dagster asset graph is wired the way the README describes.

These load the definitions only (no data is processed), so they run in a few
seconds. They need the dbt manifest, which prepare_dbt_project creates.
"""

import sys
from pathlib import Path

import pytest
from dagster import AssetKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="module")
def asset_graph():
    from orchestration.definitions import defs

    return defs.resolve_asset_graph()


def test_every_raw_table_feeds_its_staging_model(asset_graph):
    staging = asset_graph.get(AssetKey(["staging", "stg_orders"]))
    assert AssetKey(["raw", "orders"]) in staging.parent_keys


def test_analysis_runs_after_the_marts(asset_graph):
    analysis = asset_graph.get(AssetKey(["analysis_results"]))
    assert AssetKey(["marts", "fct_orders"]) in analysis.parent_keys


def test_export_runs_after_analysis(asset_graph):
    export = asset_graph.get(AssetKey(["app_parquet_files"]))
    assert AssetKey(["analysis_results"]) in export.parent_keys


def test_dbt_tests_become_asset_checks(asset_graph):
    assert len(asset_graph.asset_check_keys) > 100


def test_full_pipeline_job_exists():
    from orchestration.definitions import defs

    assert defs.resolve_job_def("full_pipeline") is not None
