"""The tools the diagnosis agent can use, plus their descriptions for the model.

Each tool is a plain Python function that returns text. The model never touches files
or the database directly: it asks for a tool, our code runs it, and the text goes back.
"""
import json
import re
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "warehouse.duckdb"
RUNS = ROOT / "runs"
LANDING = ROOT / "data" / "landing"

STEPS = ["ingest", "dbt_run", "dbt_test"]
ROOT_CAUSES = ["renamed_column", "type_change", "missing_file", "null_spike", "duplicates", "row_count_drop", "other"]
MAX_LOG_CHARS = 6000
MAX_ROWS = 30


def find_failed_step(day: str) -> str | None:
    """Look at the saved logs and return the first step that did not succeed (None if all passed)."""
    for step in STEPS:
        log = RUNS / day / f"{step}.log"
        if not log.exists():
            return None
        text = log.read_text(encoding="utf-8", errors="replace")
        succeeded = text.startswith("Loaded") if step == "ingest" else "Completed successfully" in text
        if not succeeded:
            return step
    return None


def read_log(day: str, step: str) -> str:
    """Return the saved log of one pipeline step. Very long logs keep their start and end."""
    if step not in STEPS:
        return f"Unknown step '{step}'. Choose one of: {', '.join(STEPS)}."
    path = RUNS / day / f"{step}.log"
    if not path.exists():
        return f"No log for '{step}': that step did not run."
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) > MAX_LOG_CHARS:
        text = text[:1500] + "\n... [middle of the log cut out] ...\n" + text[-4500:]
    return text or "(the log is empty)"


def get_dbt_results(day: str, kind: str) -> str:
    """Summarise dbt's machine-readable results: which models errored or which tests failed."""
    if kind not in ("run", "test"):
        return "kind must be 'run' or 'test'."
    path = RUNS / day / f"dbt_{kind}_results.json"
    if not path.exists():
        return f"No dbt {kind} results: 'dbt {kind}' did not run or crashed before writing them."
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    bad = [r for r in results if r["status"] not in ("pass", "success")]
    lines = [f"dbt {kind}: {len(results) - len(bad)} passed, {len(bad)} did not pass"]
    for r in bad:
        name = r["unique_id"].split(".")[2]
        lines.append(f"- {name}: status={r['status']}, failing_rows={r.get('failures')}, message={r.get('message')}")
    return "\n".join(lines)


def run_sql(query: str) -> str:
    """Run ONE read-only SQL query on the warehouse and return up to 30 rows as text."""
    q = query.strip().rstrip(";").strip()
    if ";" in q or not re.match(r"(?i)^(select|with|describe|show|summarize)\b", q):
        return "Rejected: send exactly one read-only query (SELECT, WITH, DESCRIBE, SHOW or SUMMARIZE)."
    try:
        # Two safety layers: read_only blocks any change to the data, and
        # enable_external_access=False blocks reading or writing other files.
        con = duckdb.connect(str(DB_PATH), read_only=True, config={"enable_external_access": False})
        cursor = con.execute(q)
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS + 1)
        con.close()
    except Exception as error:
        return f"SQL error: {error}"
    if not rows:
        return " | ".join(columns) + "\n(no rows)"
    lines = [" | ".join(columns)] + [" | ".join(str(v) for v in row) for row in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        lines.append(f"... (only the first {MAX_ROWS} rows are shown)")
    return "\n".join(lines)


def inspect_input_file(day: str) -> str:
    """Describe this day's input file: whether it exists, its row count, and its columns with types."""
    path = LANDING / f"trips_{day}.parquet"
    if not path.exists():
        return f"The input file {path.name} does not exist in the landing folder."
    source = f"read_parquet('{path.as_posix()}')"
    try:
        con = duckdb.connect()
        columns = con.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()
        n_rows = con.execute(f"SELECT count(*) FROM {source}").fetchone()[0]
        con.close()
    except Exception as error:
        return f"Could not read {path.name}: {error}"
    return f"{path.name}: {n_rows} rows\ncolumns: " + ", ".join(f"{c[0]} ({c[1]})" for c in columns)


def call_tool(name: str, args: dict, day: str) -> str:
    """Run the tool the model asked for. The day is fixed by us, so the model can't wander off."""
    if name == "read_log":
        return read_log(day, args.get("step", ""))
    if name == "get_dbt_results":
        return get_dbt_results(day, args.get("kind", ""))
    if name == "run_sql":
        return run_sql(args.get("query", ""))
    if name == "inspect_input_file":
        return inspect_input_file(day)
    return f"Unknown tool: {name}"


def _tool(name: str, description: str, properties: dict) -> dict:
    """Build a tool description in the format the OpenAI Responses API expects."""
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        "strict": True,
    }


NULLABLE_TEXT = {"type": ["string", "null"]}

TOOLS = [
    _tool(
        "read_log",
        "Read the saved log of one pipeline step from this run.",
        {"step": {"type": "string", "enum": STEPS}},
    ),
    _tool(
        "get_dbt_results",
        "Summary of dbt's results: which models errored, or which data tests failed and how many rows failed.",
        {"kind": {"type": "string", "enum": ["run", "test"]}},
    ),
    _tool(
        "run_sql",
        "Run ONE read-only SQL query (DuckDB dialect) on the warehouse. Tables: raw_trips (every loaded row, "
        "with a load_date column), stg_trips (cleaned view of raw_trips) and daily_trips (one row per pickup_date). "
        "Returns at most 30 rows, so aggregate with GROUP BY.",
        {"query": {"type": "string"}},
    ),
    _tool(
        "inspect_input_file",
        "Describe this run's input file in the landing folder: does it exist, how many rows, which columns and types.",
        {},
    ),
    _tool(
        "submit_diagnosis",
        "Submit your final diagnosis. Call this exactly once, when you are done investigating.",
        {
            "root_cause": {"type": "string", "enum": ROOT_CAUSES},
            "summary": {"type": "string", "description": "One or two plain-English sentences."},
            "evidence": {"type": "array", "items": {"type": "string"}, "description": "Facts you saw in tool results."},
            "affected_column": {**NULLABLE_TEXT, "description": "The column involved, or null if none."},
            "affected_day": {**NULLABLE_TEXT, "description": "The day (YYYY-MM-DD) whose data is wrong, or null."},
            "suggested_fix": {"type": "string"},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        },
    ),
]