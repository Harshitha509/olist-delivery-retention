"""Run the whole pipeline end to end, without the Dagster UI.

    python run_pipeline.py

Steps (the same Dagster asset graph the UI shows):
    1. load the 9 Olist CSVs into DuckDB (raw schema)
    2. dbt build: staging -> intermediate -> marts, with all tests
    3. compute headline metrics -> analysis/outputs/results.json
    4. export dashboard tables -> app/data/*.parquet

The total runtime is recorded in the "pipeline" section of results.json.
"""

import json
import sys
import time
from datetime import datetime, timezone

from orchestration.project import PROJECT_ROOT, prepare_dbt_project

RESULTS_PATH = PROJECT_ROOT / "analysis" / "outputs" / "results.json"


def run_full_pipeline() -> bool:
    """Execute every asset in dependency order. Returns True on success."""
    # parse the current dbt models first, so the asset graph is never stale
    prepare_dbt_project(force=True)

    from orchestration.definitions import defs  # imported after the dbt manifest exists

    job = defs.resolve_job_def("full_pipeline")
    result = job.execute_in_process()
    return result.success


def record_runtime(runtime_seconds: float, success: bool) -> None:
    """Add the end-to-end runtime to results.json (written by the analysis step)."""
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    results["pipeline"] = {
        "runtime_seconds": round(runtime_seconds, 1),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "success": success,
        "note": "End-to-end time of `python run_pipeline.py` on the author's laptop "
                "(ingestion + dbt build with tests + analysis + export).",
    }
    RESULTS_PATH.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")


def main() -> int:
    """Run the pipeline, print a short summary and return a shell exit code."""
    start = time.perf_counter()
    success = run_full_pipeline()
    runtime = time.perf_counter() - start

    if not success:
        print(f"\nPipeline FAILED after {runtime:.1f}s - see the log above.")
        return 1

    record_runtime(runtime, success)
    print(f"\nPipeline finished in {runtime:.1f}s.")
    print(f"Results:   {RESULTS_PATH.relative_to(PROJECT_ROOT).as_posix()}")
    print("App data:  app/data/*.parquet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
