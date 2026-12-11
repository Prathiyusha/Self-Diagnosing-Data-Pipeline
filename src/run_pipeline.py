"""Run the whole pipeline for one day: ingest -> dbt run -> dbt test.

Usage (from the project root):

    python src/run_pipeline.py 2024-01-15

Every step's output is saved in runs/<day>/ so a failure can be inspected later.
Exit code is 0 if every step passed and 1 if any step failed.
"""
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DBT_DIR = ROOT / "taxi_dbt"
# The dbt program that lives next to the Python running this script (same virtual environment).
DBT = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
DBT_RESULTS = DBT_DIR / "target" / "run_results.json"


def run_step(name: str, cmd: list, cwd: Path, out_dir: Path) -> bool:
    """Run one command, save its output to <out_dir>/<name>.log, return True if it succeeded."""
    if name.startswith("dbt"):
        DBT_RESULTS.unlink(missing_ok=True)  # so we never copy a stale results file
    result = subprocess.run(
        cmd,
        cwd=cwd,
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    (out_dir / f"{name}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    if name.startswith("dbt") and DBT_RESULTS.exists():
        # dbt writes a machine-readable summary of every model and test result
        shutil.copy(DBT_RESULTS, out_dir / f"{name}_results.json")
    ok = result.returncode == 0
    print(f"[{name}] {'ok' if ok else 'FAILED'}")
    return ok


def main(day: str) -> int:
    day = date.fromisoformat(day).isoformat()  # rejects anything that isn't YYYY-MM-DD
    out_dir = ROOT / "runs" / day
    shutil.rmtree(out_dir, ignore_errors=True)  # start clean so old logs can't confuse us
    out_dir.mkdir(parents=True)

    steps = [
        ("ingest", [sys.executable, "src/ingest.py", day], ROOT),
        ("dbt_run", [str(DBT), "--no-use-colors", "run"], DBT_DIR),
        ("dbt_test", [str(DBT), "--no-use-colors", "test"], DBT_DIR),
    ]
    for name, cmd, cwd in steps:
        if not run_step(name, cmd, cwd, out_dir):
            print(f"Pipeline FAILED at '{name}'. See {out_dir / (name + '.log')}")
            return 1
    print(f"Pipeline OK for {day}. Logs saved in {out_dir}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/run_pipeline.py YYYY-MM-DD")
    sys.exit(main(sys.argv[1]))