"""Download one month of NYC yellow-taxi data and split it into one file per day.

The daily files in data/landing/ act like a "landing zone": each day a new
file arrives and the pipeline loads it. Run this once, from the project root:

    python src/prepare_data.py
"""
from pathlib import Path

import duckdb
import requests

MONTH = "2024-01"
URL = f"https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{MONTH}.parquet"
RAW = Path(f"data/raw/yellow_tripdata_{MONTH}.parquet")
LANDING = Path("data/landing")


def download() -> None:
    if RAW.exists():
        print(f"Already downloaded: {RAW}")
        return
    RAW.parent.mkdir(parents=True, exist_ok=True)
    tmp = RAW.with_suffix(".part")  # so a cut-off download never looks finished
    print("Downloading (about 50 MB)...")
    with requests.get(URL, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
    tmp.replace(RAW)


def split_by_day() -> None:
    LANDING.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()  # in-memory, nothing is saved
    # Keep only trips whose pickup falls inside the month (the raw file has a few stray dates).
    con.execute(f"""
        CREATE TABLE trips AS
        SELECT * FROM read_parquet('{RAW.as_posix()}')
        WHERE tpep_pickup_datetime >= DATE '{MONTH}-01'
          AND tpep_pickup_datetime <  DATE '{MONTH}-01' + INTERVAL 1 MONTH
    """)
    days = [
        row[0]
        for row in con.execute(
            "SELECT DISTINCT CAST(tpep_pickup_datetime AS DATE) FROM trips ORDER BY 1"
        ).fetchall()
    ]
    for day in days:
        out = LANDING / f"trips_{day}.parquet"
        con.execute(f"""
            COPY (SELECT * FROM trips WHERE CAST(tpep_pickup_datetime AS DATE) = DATE '{day}')
            TO '{out.as_posix()}' (FORMAT PARQUET)
        """)
    print(f"Wrote {len(days)} daily files to {LANDING}/")


if __name__ == "__main__":
    download()
    split_by_day()