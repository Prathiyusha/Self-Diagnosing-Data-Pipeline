"""Try each failure type once on a single day and show how each one looks.

Usage (from the project root):

    python src/try_failures.py
    python src/try_failures.py 2024-01-25     # use a different day

For each failure: break the day, run the pipeline, show what went wrong, then fix it.
The database is back to clean data when it finishes.
"""
import re
import subprocess
import sys
from pathlib import Path

from inject_failure import FAILURES, inject, reset

ROOT = Path(__file__).resolve().parent.parent


def run_pipeline(day: str) -> str:
    """Run the pipeline. Returns the name of the step that failed, or '' if all passed."""
    result = subprocess.run(
        [sys.executable, "src/run_pipeline.py", day],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    for line in result.stdout.splitlines():
        if line.startswith("Pipeline FAILED at"):
            return line.split("'")[1]
    return ""


def key_line(day: str, step: str) -> str:
    """Pick the most telling line from the failed step's log."""
    text = (ROOT / "runs" / day / f"{step}.log").read_text(encoding="utf-8")
    if step == "dbt_test":
        match = re.search(r"FAIL (\d+) (\S+)", text)  # e.g. "FAIL 21553 not_null_stg_trips_fare_amount"
        return f"{match.group(2)} found {match.group(1)} bad row(s)" if match else "a test failed"
    lines = [line.strip() for line in text.splitlines()]
    errors = [line for line in lines if "Error" in line or "Exception" in line]
    return errors[-1] if errors else lines[-1]


def main(day: str) -> None:
    summary = []
    for failure in FAILURES:
        print(f"\n--- {failure}")
        print(inject(failure, day))
        step = run_pipeline(day)
        detail = key_line(day, step) if step else "the pipeline passed, so nothing noticed!"
        summary.append((failure, step or "-", detail))
        print(reset(day))
        if step != "ingest":  # bad rows reached the database, so reload the clean day
            run_pipeline(day)

    print("\nSUMMARY")
    for failure, step, detail in summary:
        print(f"{failure:15} failed at {step:9} {detail}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "2024-01-20")