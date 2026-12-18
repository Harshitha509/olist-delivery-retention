"""Paths and the dbt project handle shared by the Dagster code and run_pipeline.py."""

from pathlib import Path

from dagster_dbt import DbtProject

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DBT_PROJECT_DIR = PROJECT_ROOT / "dbt_project"

# profiles.yml lives inside dbt_project/ and uses a path relative to it.
olist_dbt_project = DbtProject(project_dir=DBT_PROJECT_DIR, profiles_dir=DBT_PROJECT_DIR)


def prepare_dbt_project(force: bool = False) -> None:
    """Make sure dbt packages are installed and manifest.json is up to date.

    Dagster builds the dbt asset graph from manifest.json, which lives in the
    gitignored target/ folder. On a fresh clone it does not exist yet, so we
    run `dbt deps` + `dbt parse` here. `dagster dev` re-parses on every reload
    so model edits show up immediately; run_pipeline.py passes force=True to
    always use the current models.
    """
    if force or not olist_dbt_project.manifest_path.exists():
        olist_dbt_project.preparer.prepare(olist_dbt_project)
    else:
        olist_dbt_project.prepare_if_dev()
