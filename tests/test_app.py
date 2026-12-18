"""Smoke tests for the Streamlit dashboard: every tab renders from app/data alone."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1] / "app"


def test_app_renders_all_tabs_without_errors():
    app = AppTest.from_file(str(APP_DIR / "streamlit_app.py"), default_timeout=60).run()
    assert not app.exception
    assert len(app.tabs) == 6


def test_controls_do_not_break_the_app():
    app = AppTest.from_file(str(APP_DIR / "streamlit_app.py"), default_timeout=60).run()
    app.radio[0].set_value("Origin (seller)").run()
    app.checkbox[0].check().run()
    app.slider[0].set_value(0).run()
    assert not app.exception


def test_app_code_never_touches_the_warehouse():
    """The deployed app must work with only app/requirements.txt and the parquet files."""
    source = "".join(p.read_text(encoding="utf-8") for p in APP_DIR.glob("*.py"))
    assert "import duckdb" not in source
    assert "olist.duckdb" not in source


def test_app_requirements_are_minimal():
    packages = [line.split("==")[0] for line in (APP_DIR / "requirements.txt").read_text().splitlines()
                if line and not line.startswith("#")]
    assert sorted(packages) == ["pandas", "plotly", "pyarrow", "streamlit"]
