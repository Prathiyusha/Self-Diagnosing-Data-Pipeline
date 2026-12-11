"""Measure how often the agent finds the right root cause.

Usage (from the project root):

    python src/run_eval.py --quick            # one scenario per failure type (6 scenarios)
    python src/run_eval.py                    # all 20 scenarios
    python src/run_eval.py --only duplicates  # just one failure type
    python src/run_eval.py --effort medium    # try a different thinking effort
    python src/run_eval.py --model gpt-6-astra

For each scenario: break a day, run the pipeline, ask the agent what went wrong, score the
answer against the truth, then restore the day. Results are saved in the eval/ folder.
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import agent
from inject_failure import FAILURES, RENAMES, inject, reset
from try_failures import run_pipeline

EVAL_DIR = Path(__file__).resolve().parent.parent / "eval"

# (failure type, day, column, fraction). The failure type is the correct answer.
SCENARIOS = [
    ("renamed_column", "2024-01-05", "fare_amount", None),
    ("renamed_column", "2024-01-12", "total_amount", None),
    ("renamed_column", "2024-01-18", "trip_distance", None),
    ("renamed_column", "2024-01-27", "passenger_count", None),
    ("null_spike", "2024-01-08", "fare_amount", 0.20),
    ("null_spike", "2024-01-14", "total_amount", 0.01),
    ("null_spike", "2024-01-22", "PULocationID", 0.40),
    ("null_spike", "2024-01-29", "tpep_dropoff_datetime", 0.10),
    ("duplicates", "2024-01-03", None, 0.02),
    ("duplicates", "2024-01-16", None, 0.05),
    ("duplicates", "2024-01-25", None, 0.10),
    ("missing_file", "2024-01-09", None, None),
    ("missing_file", "2024-01-19", None, None),
    ("missing_file", "2024-01-30", None, None),
    ("type_change", "2024-01-07", "fare_amount", None),
    ("type_change", "2024-01-21", "trip_distance", None),
    ("type_change", "2024-01-28", "tip_amount", None),
    ("row_count_drop", "2024-01-11", None, 0.02),
    ("row_count_drop", "2024-01-24", None, 0.05),
    ("row_count_drop", "2024-01-31", None, 0.10),
]

# The same column has a raw name and a cleaned name, so accept both.
ALIASES = {
    "pulocationid": {"pickup_location_id"},
    "dolocationid": {"dropoff_location_id"},
    "tpep_pickup_datetime": {"pickup_at"},
    "tpep_dropoff_datetime": {"dropoff_at"},
}
COLUMN_SCORED = {"renamed_column", "null_spike", "type_change"}


def accepted_names(failure: str, column: str) -> set:
    names = {column.lower()} | ALIASES.get(column.lower(), set())
    if failure == "renamed_column":
        names.add(RENAMES.get(column, column + "_v2").lower())  # the new name counts too
    return names


def matches(answer, names: set) -> bool:
    text = (answer or "").lower().strip().strip("`'\"")
    return any(text == name or text.endswith("." + name) for name in names)


def run_scenario(failure, day, column, fraction, model) -> dict:
    row = {"failure": failure, "day": day, "column": column, "fraction": fraction}
    failed_step = ""
    try:
        row["injected"] = inject(failure, day, column, fraction)
        failed_step = run_pipeline(day)
        row["pipeline_failed_at"] = failed_step or None
        if not failed_step:
            row["status"] = "undetected"  # our own checks missed it, so there is nothing to diagnose
            return row
        started = time.time()
        try:
            row["diagnosis"] = agent.diagnose(day, model=model)
            row["status"] = "ok"
        except (Exception, SystemExit) as error:
            row["status"] = "error"
            row["error"] = str(error)[:300]
        row["seconds"] = round(time.time() - started, 1)
    finally:  # always put the day back, even if you stop the run with Ctrl+C
        reset(day)
        if failed_step != "ingest":  # bad rows may have reached the database
            run_pipeline(day)
    return row


def score(row: dict) -> None:
    diagnosis = row.get("diagnosis")
    row["root_cause_correct"] = bool(diagnosis) and diagnosis["root_cause"] == row["failure"]
    if row["failure"] in COLUMN_SCORED and row["column"]:
        names = accepted_names(row["failure"], row["column"])
        row["column_correct"] = bool(diagnosis) and matches(diagnosis.get("affected_column"), names)
    else:
        row["column_correct"] = None  # not applicable
    row["day_correct"] = bool(diagnosis) and diagnosis.get("affected_day") == row["day"]


def percent(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "n/a"


def build_report(rows: list, model: str, effort: str) -> str:
    asked = [r for r in rows if r["status"] in ("ok", "error")]
    right = [r for r in asked if r["root_cause_correct"]]
    column_rows = [r for r in asked if r["column_correct"] is not None]
    cost = sum(r["diagnosis"]["cost_usd"] for r in asked if r.get("diagnosis"))
    calls = [len(r["diagnosis"]["tool_calls"]) for r in asked if r.get("diagnosis")]
    undetected = [r for r in rows if r["status"] == "undetected"]

    lines = [
        f"# Agent evaluation: {model} (effort: {effort})",
        "",
        f"Run on {datetime.now():%Y-%m-%d %H:%M}. Each scenario breaks one day of the pipeline in a known way.",
        "",
        f"- **Root-cause accuracy: {percent(len(right), len(asked))}**",
        f"- Right column (where it applies): {percent(sum(r['column_correct'] for r in column_rows), len(column_rows))}",
        f"- Right day: {percent(sum(r['day_correct'] for r in asked), len(asked))}",
        f"- Average tool calls per diagnosis: {sum(calls) / len(calls):.1f}" if calls else "- Average tool calls: n/a",
        f"- Total API cost: ${cost:.4f}",
    ]
    if undetected:
        lines.append(f"- Failures the pipeline's own checks missed (agent never asked): {len(undetected)}")
    lines += ["", "## By failure type", "", "| Failure | Correct |", "|---|---|"]
    for failure in FAILURES:
        group = [r for r in asked if r["failure"] == failure]
        if group:
            lines.append(f"| {failure} | {percent(sum(r['root_cause_correct'] for r in group), len(group))} |")
    lines += ["", "## Every scenario", "", "| # | Injected | Day | Agent said | Result | Tool calls | Cost |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        said = r["diagnosis"]["root_cause"] if r.get("diagnosis") else r["status"]
        result = "undetected" if r["status"] == "undetected" else ("correct" if r["root_cause_correct"] else "WRONG")
        extra = r.get("diagnosis")
        lines.append(
            f"| {i} | {r['failure']} | {r['day']} | {said} | {result} | "
            f"{len(extra['tool_calls']) if extra else '-'} | {'$%.4f' % extra['cost_usd'] if extra else '-'} |"
        )
    wrong = [r for r in asked if not r["root_cause_correct"]]
    if wrong:
        lines += ["", "## Mistakes", ""]
        for r in wrong:
            text = r["diagnosis"]["summary"] if r.get("diagnosis") else r.get("error", "")
            lines.append(f"- **{r['failure']} on {r['day']}** ({r.get('injected', '')}): {text}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true", help="one scenario per failure type")
    parser.add_argument("--only", choices=FAILURES, help="run only this failure type")
    parser.add_argument("--model", default=agent.MODEL)
    parser.add_argument("--effort", default=agent.EFFORT, help="none, low, medium, high ...")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    agent.EFFORT = args.effort

    scenarios = SCENARIOS
    suffix = ""
    if args.quick:
        scenarios = [next(s for s in SCENARIOS if s[0] == f) for f in FAILURES]
        suffix = "_quick"
    elif args.only:
        scenarios = [s for s in SCENARIOS if s[0] == args.only]
        suffix = f"_only-{args.only}"

    print("Checking that the clean pipeline passes first...")
    if run_pipeline("2024-01-15"):
        sys.exit("The pipeline already fails on clean data. For any day you broke earlier, run:\n"
                 "  python src/inject_failure.py reset YYYY-MM-DD\n  python src/run_pipeline.py YYYY-MM-DD")

    rows = []
    for i, (failure, day, column, fraction) in enumerate(scenarios, 1):
        print(f"\n[{i}/{len(scenarios)}] {failure} on {day}" + (f" ({column})" if column else ""))
        row = run_scenario(failure, day, column, fraction, args.model)
        score(row)
        rows.append(row)
        if row["status"] == "undetected":
            print("   the pipeline did not fail, so its own checks missed this one")
        elif row["status"] == "error":
            print(f"   agent error: {row['error']}")
        else:
            d = row["diagnosis"]
            verdict = "CORRECT" if row["root_cause_correct"] else f"WRONG (truth: {failure})"
            print(f"   agent says: {d['root_cause']} -> {verdict}  "
                  f"({len(d['tool_calls'])} tool calls, ${d['cost_usd']:.4f}, {row['seconds']}s)")

    EVAL_DIR.mkdir(exist_ok=True)
    name = f"results_{args.model}_{args.effort}{suffix}"
    (EVAL_DIR / f"{name}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    report = build_report(rows, args.model, args.effort)
    (EVAL_DIR / f"{name}.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    print(f"\nSaved to eval/{name}.md and eval/{name}.json")


if __name__ == "__main__":
    main()