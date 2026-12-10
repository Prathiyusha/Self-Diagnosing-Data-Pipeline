"""Load one day of taxi trips from data/landing/ into DuckDB.

Usage (from the project root):

    python src/ingest.py 2024-01-15
"""
import sys
from datetime import date
from pathlib import Path

import duckdb

DB_PATH = "warehouse.duckdb"
LANDING = Path("data/landing")


def load_day(day: str) -> int:
    day = date.fromisoformat(day).isoformat()  # rejects anything that isn't YYYY-MM-DD
    src = LANDING / f"trips_{day}.parquet"
    if not src.exists():
        raise FileNotFoundError(f"No landing file for {day}: {src}")

    with duckdb.connect(DB_PATH) as con:
        # First run only: create the table using the file's columns plus load_date.
        con.execute(f"""
            CREATE TABLE IF NOT EXISTS raw_trips AS
            SELECT *, DATE '{day}' AS load_date
            FROM read_parquet('{src.as_posix()}') LIMIT 0
        """)
        # One transaction: if anything below fails, the day's old rows are kept.
        con.execute("BEGIN")
        # Delete-then-insert makes re-running the same day safe (no duplicate rows).
        con.execute(f"DELETE FROM raw_trips WHERE load_date = DATE '{day}'")
        # BY NAME matches columns by name, so a renamed column fails loudly.
        con.execute(f"""
            INSERT INTO raw_trips BY NAME
            SELECT *, DATE '{day}' AS load_date
            FROM read_parquet('{src.as_posix()}')
        """)
        con.execute("COMMIT")
        n = con.execute(
            f"SELECT count(*) FROM raw_trips WHERE load_date = DATE '{day}'"
        ).fetchone()[0]
    print(f"Loaded {n:,} rows for {day}")
    return n


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/ingest.py YYYY-MM-DD")
    load_day(sys.argv[1])