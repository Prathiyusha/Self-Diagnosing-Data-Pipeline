"""Break one day of the pipeline on purpose.

Usage (from the project root):

    python src/inject_failure.py null_spike 2024-01-20
    python src/inject_failure.py renamed_column 2024-01-20 --column fare_amount
    python src/inject_failure.py reset 2024-01-20

Failure types:
    renamed_column  a column gets a new name upstream
    null_spike      a share of one column's values become NULL
    duplicates      a share of the rows appear twice
    missing_file    the day's file never arrives
    type_change     a number column turns into text like "$12.50"
    row_count_drop  most of the day's rows go missing

--fraction means: share of values nulled (null_spike), share of rows duplicated
(duplicates), or share of rows KEPT (row_count_drop).

The clean file is copied to data/backup/ the first time, so `reset` can restore it.
After a reset, run the pipeline for that day again to reload the clean data.
"""
import argparse
import shutil
from datetime import date
from pathlib import Path

import duckdb

LANDING = Path("data/landing")
BACKUP = Path("data/backup")

FAILURES = ["renamed_column", "null_spike", "duplicates", "missing_file", "type_change", "row_count_drop"]
DEFAULT_COLUMN = {"renamed_column": "fare_amount", "null_spike": "fare_amount", "type_change": "fare_amount"}
DEFAULT_FRACTION = {"null_spike": 0.20, "duplicates": 0.05, "row_count_drop": 0.05}
RENAMES = {
    "fare_amount": "fare_amt",
    "total_amount": "total_charge",
    "trip_distance": "distance_miles",
    "tip_amount": "tip",
    "passenger_count": "num_passengers",
}


def inject(failure: str, day: str, column: str | None = None, fraction: float | None = None) -> str:
    """Break the landing file for `day`. Returns a one-line description of what was done."""
    day = date.fromisoformat(day).isoformat()
    target = LANDING / f"trips_{day}.parquet"
    backup = BACKUP / f"trips_{day}.parquet"
    if not backup.exists():
        BACKUP.mkdir(parents=True, exist_ok=True)
        shutil.copy(target, backup)  # keep the clean original
    column = column or DEFAULT_COLUMN.get(failure)
    fraction = fraction or DEFAULT_FRACTION.get(failure)

    if failure == "missing_file":
        target.unlink(missing_ok=True)
        return f"{day}: deleted {target}"

    clean = f"read_parquet('{backup.as_posix()}')"
    # Picks a repeatable share of rows (no randomness, so every run breaks the same rows).
    key = "concat_ws('|', tpep_pickup_datetime, tpep_dropoff_datetime, PULocationID, DOLocationID, fare_amount)"
    pick = f"hash({key}) % 1000 < {int((fraction or 0) * 1000)}"

    if failure == "renamed_column":
        new = RENAMES.get(column, column + "_v2")
        query = f'SELECT * EXCLUDE ("{column}"), "{column}" AS "{new}" FROM {clean}'
        msg = f"renamed column {column} to {new}"
    elif failure == "null_spike":
        query = f'SELECT * REPLACE (CASE WHEN {pick} THEN NULL ELSE "{column}" END AS "{column}") FROM {clean}'
        msg = f"set {fraction:.0%} of {column} to NULL"
    elif failure == "duplicates":
        query = f"SELECT * FROM {clean} UNION ALL SELECT * FROM {clean} WHERE {pick}"
        msg = f"duplicated {fraction:.0%} of the rows"
    elif failure == "type_change":
        query = f"""SELECT * REPLACE ('$' || CAST("{column}" AS VARCHAR) AS "{column}") FROM {clean}"""
        msg = f'turned {column} into text like "$12.5"'
    elif failure == "row_count_drop":
        query = f"SELECT * FROM {clean} WHERE {pick}"
        msg = f"kept only {fraction:.0%} of the rows"
    else:
        raise ValueError(f"Unknown failure type: {failure}")

    duckdb.sql(f"COPY ({query}) TO '{target.as_posix()}' (FORMAT PARQUET)")
    return f"{day}: {msg}"


def reset(day: str) -> str:
    """Put the clean file back for `day`."""
    day = date.fromisoformat(day).isoformat()
    backup = BACKUP / f"trips_{day}.parquet"
    if not backup.exists():
        return f"{day}: nothing to reset"
    shutil.copy(backup, LANDING / f"trips_{day}.parquet")
    return f"{day}: restored the clean file"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("failure", choices=FAILURES + ["reset"])
    parser.add_argument("day", help="YYYY-MM-DD")
    parser.add_argument("--column", help="which column to break (where it applies)")
    parser.add_argument("--fraction", type=float, help="how much to break, between 0 and 1")
    args = parser.parse_args()
    if args.failure == "reset":
        print(reset(args.day))
    else:
        print(inject(args.failure, args.day, args.column, args.fraction))