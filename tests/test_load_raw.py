"""Tests for ingestion/load_raw.py using tiny fake CSVs (no real data needed)."""

import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingestion.load_raw import SOURCE_FILES, load_all  # noqa: E402


@pytest.fixture
def raw_dir(tmp_path: Path) -> Path:
    """Write a two-row CSV for every expected source file."""
    folder = tmp_path / "raw"
    folder.mkdir()
    for file_name in SOURCE_FILES:
        (folder / file_name).write_text('"id","zip"\n"a","01037"\n"b","99999"\n', encoding="utf-8")
    return folder


def test_loads_every_table_with_correct_counts(raw_dir, tmp_path):
    counts = load_all(raw_dir, tmp_path / "test.duckdb")
    assert set(counts) == set(SOURCE_FILES.values())
    assert all(rows == 2 for rows in counts.values())


def test_rerun_replaces_instead_of_duplicating(raw_dir, tmp_path):
    db_path = tmp_path / "test.duckdb"
    load_all(raw_dir, db_path)
    second_run = load_all(raw_dir, db_path)
    assert second_run["orders"] == 2


def test_columns_stay_text_so_leading_zeros_survive(raw_dir, tmp_path):
    db_path = tmp_path / "test.duckdb"
    load_all(raw_dir, db_path)
    with duckdb.connect(str(db_path), read_only=True) as con:
        zips = con.execute("SELECT zip FROM raw.customers ORDER BY zip").fetchall()
    assert zips[0][0] == "01037"


def test_missing_file_fails_with_clear_message(raw_dir, tmp_path):
    (raw_dir / "olist_orders_dataset.csv").unlink()
    with pytest.raises(FileNotFoundError, match="olist_orders_dataset.csv"):
        load_all(raw_dir, tmp_path / "test.duckdb")
