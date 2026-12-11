"""An AI agent that diagnoses why the pipeline failed for one day.

Usage (from the project root):

    python src/agent.py 2024-01-20

How it works: the model gets a description of the pipeline and a set of tools. It decides
which tool to use, our code runs it and sends the result back, and this repeats until the
model submits a diagnosis. The diagnosis is printed and saved as runs/<day>/diagnosis.md.
"""
import truststore; truststore.inject_into_ssl()  # use the Windows certificate store

import json
import sys
from datetime import date

from dotenv import load_dotenv
from openai import OpenAI

import agent_tools as tools

load_dotenv()

MODEL = "gpt-6-luna"
EFFORT = "low"  # how hard the model thinks: none, low, medium, high, ...
MAX_STEPS = 10  # most model calls per diagnosis, so a confused agent can't loop forever
PRICE_IN, PRICE_OUT = 0.10 / 1e6, 0.50 / 1e6  # approximate dollars per token for gpt-6-luna

SYSTEM_PROMPT = """You are an on-call data engineer. A daily pipeline failed and you must find the root cause.

The pipeline runs these steps for one day of NYC taxi trips and stops at the first failure:
1. ingest: loads the day's file (data/landing/trips_<day>.parquet) into the DuckDB table raw_trips. Each row gets a load_date column holding that day.
2. dbt_run: builds stg_trips (a cleaned view over raw_trips, one row per trip with a trip_id) and daily_trips (one row per pickup_date with trip_count and totals).
3. dbt_test: checks the data. On stg_trips: not_null on trip_id, pickup_at, dropoff_at, pickup_location_id, dropoff_location_id, fare_amount and total_amount; unique trip_id; payment_type between 0 and 6. On daily_trips: pickup_date not null and unique, and no day may have fewer than 40,000 trips.

Possible root causes (pick exactly one):
- renamed_column: the input file has a column under a different name than the pipeline expects.
- type_change: a column's values changed type or format (for example numbers became text).
- missing_file: the day's input file did not arrive.
- null_spike: a column that should always have a value suddenly has many NULLs.
- duplicates: the same rows appear more than once.
- row_count_drop: the day has far fewer rows than normal.
- other: nothing above fits (explain in the summary).

How to work:
- Start with the log of the step that failed.
- If a data test failed, use run_sql to confirm what is wrong in the data and which load_date is affected. Compare it with other days.
- Base every claim on evidence from tool results. Do not guess.
- Use as few tool calls as you can. When you are sure, call submit_diagnosis once.
- Write for a busy engineer: plain English, short."""


def diagnose(day: str, model: str = MODEL) -> dict:
    """Investigate the failed run of `day` and return the diagnosis as a dict."""
    day = date.fromisoformat(day).isoformat()
    failed_step = tools.find_failed_step(day)
    if failed_step is None:
        raise SystemExit(f"No failed step found for {day}. Run the pipeline on a broken day first.")

    client = OpenAI()
    messages = [{"role": "user", "content": f"The pipeline run for {day} failed at the '{failed_step}' step. Find the root cause."}]
    tool_calls, tokens_in, tokens_out = [], 0, 0

    for _ in range(MAX_STEPS):
        response = client.responses.create(
            model=model,
            instructions=SYSTEM_PROMPT,
            tools=tools.TOOLS,
            input=messages,
            reasoning={"effort": EFFORT},
        )
        tokens_in += response.usage.input_tokens
        tokens_out += response.usage.output_tokens
        messages += response.output  # keep everything the model produced, so it remembers its own steps

        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:  # it answered in plain text instead of using a tool
            messages.append({"role": "user", "content": "Please finish by calling submit_diagnosis."})
            continue

        for call in calls:
            try:
                args = json.loads(call.arguments)
            except json.JSONDecodeError:
                messages.append({"type": "function_call_output", "call_id": call.call_id, "output": "Invalid JSON arguments. Try again."})
                continue
            if call.name == "submit_diagnosis":
                cost = tokens_in * PRICE_IN + tokens_out * PRICE_OUT
                return {**args, "failed_step": failed_step, "tool_calls": tool_calls, "cost_usd": cost}
            tool_calls.append(f"{call.name}({call.arguments})")
            output = tools.call_tool(call.name, args, day)
            messages.append({"type": "function_call_output", "call_id": call.call_id, "output": output})

    return {
        "root_cause": "other",
        "summary": "The agent used all its steps without submitting a diagnosis.",
        "evidence": [],
        "affected_column": None,
        "affected_day": None,
        "suggested_fix": "Read the logs by hand.",
        "confidence": "low",
        "failed_step": failed_step,
        "tool_calls": tool_calls,
        "cost_usd": tokens_in * PRICE_IN + tokens_out * PRICE_OUT,
    }


def format_report(day: str, d: dict) -> str:
    """Turn a diagnosis into a short markdown report."""
    lines = [
        f"# Diagnosis for {day}",
        "",
        f"**Failed step:** {d['failed_step']}",
        f"**Root cause:** {d['root_cause']} (confidence: {d['confidence']})",
    ]
    if d.get("affected_column"):
        lines.append(f"**Column:** {d['affected_column']}")
    if d.get("affected_day"):
        lines.append(f"**Day with bad data:** {d['affected_day']}")
    lines += ["", d["summary"], "", "## Evidence"]
    lines += [f"- {fact}" for fact in d["evidence"]]
    lines += ["", "## Suggested fix", d["suggested_fix"], ""]
    lines.append(f"_{len(d['tool_calls'])} tool call(s), about ${d['cost_usd']:.4f} in API cost._")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/agent.py YYYY-MM-DD")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    run_day = date.fromisoformat(sys.argv[1]).isoformat()
    print("Investigating...")
    result = diagnose(run_day)
    report = format_report(run_day, result)
    (tools.RUNS / run_day / "diagnosis.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    print("\nTool calls made:")
    for tool_call in result["tool_calls"]:
        print("  " + tool_call)