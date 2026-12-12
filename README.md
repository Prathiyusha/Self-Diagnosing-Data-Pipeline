# Self-Diagnosing Data Pipeline

[![CI](https://github.com/Prathiyusha/Self-Diagnosing-Data-Pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Prathiyusha/Self-Diagnosing-Data-Pipeline/actions/workflows/ci.yml)

A small daily data pipeline for NYC taxi trips (Python, DuckDB, dbt) plus an AI agent that explains why a run failed. When a step breaks, the agent reads the logs, queries the warehouse with read-only SQL, inspects the input file, and writes a short root-cause report.

I tested it by injecting 20 known failures into the pipeline. The agent named the correct root cause in all 20, at under a tenth of a cent per diagnosis.

## Results

| Metric | Result |
|---|---|
| Correct root cause | **20 / 20** |
| Correct column (where one applies) | 11 / 11 |
| Correct day | 20 / 20 |
| Average tool calls per diagnosis | 3.1 |
| API cost for all 20 diagnoses | $0.0156 (about $0.0008 each) |

Model: `gpt-6-luna` (OpenAI), reasoning effort `low`. Per-scenario results are in [eval/results_gpt-6-luna_low.md](eval/results_gpt-6-luna_low.md). Please read the [limitations](#limitations) before drawing conclusions from this score.

## How it works

```mermaid
flowchart LR
    F["Daily file<br/>data/landing"] --> I["ingest.py<br/>load into DuckDB"]
    I --> R["dbt run<br/>staging view and daily table"]
    R --> T["dbt test<br/>12 data tests"]
    T --> OK(["Pipeline OK"])
    I -. fails .-> A["Diagnosis agent"]
    R -. fails .-> A
    T -. fails .-> A
    A <--> TL["Tools: logs, dbt results,<br/>read-only SQL, input file"]
    A --> D["diagnosis.md<br/>cause, evidence, fix"]
```

Each day's data arrives as one Parquet file. `ingest.py` loads it into DuckDB, dbt builds a cleaned staging view and a daily summary table, and 12 dbt tests check the result. `run_pipeline.py` runs these steps in order, stops at the first failure, and saves every step's log and dbt's `run_results.json` under `runs/<day>/`.

When a step fails, `agent.py` starts a tool-calling loop with the OpenAI Responses API. The model picks a tool, the code runs it and returns the result, and this repeats until the model submits a structured diagnosis: root cause, evidence, suggested fix, and confidence.

The four tools:

| Tool | What it does |
|---|---|
| `read_log` | Returns the saved log of one pipeline step |
| `get_dbt_results` | Summarises which dbt models errored or which tests failed |
| `run_sql` | Runs one read-only DuckDB query (max 30 rows back) |
| `inspect_input_file` | Shows whether the day's file exists, its row count, and its column types |

## The six failure types

`inject_failure.py` breaks one day's input file in a repeatable way. The agent has to tell these apart.

| Failure | What happens | Caught by |
|---|---|---|
| `renamed_column` | An input column gets a new name | Ingest (column not found) |
| `type_change` | Numbers become text like `"$12.5"` | Ingest (conversion error) |
| `missing_file` | The day's file never arrives | Ingest (file not found) |
| `null_spike` | A share of one column becomes NULL | dbt `not_null` tests |
| `duplicates` | A share of the rows appear twice | dbt `unique` test on `trip_id` |
| `row_count_drop` | Most of the day's rows disappear | Custom dbt test (daily trip count floor) |

## Example diagnosis

This is a real output for a day where 20% of `fare_amount` was set to NULL:

```text
Failed step: dbt_test
Root cause: null_spike (confidence: high)
Column: fare_amount
Day with bad data: 2024-01-20

The 2024-01-20 load has a spike of NULL fare_amount values, causing the staging
not-null test to fail. Neighboring days have no fare_amount NULLs.

Evidence
- dbt_test log: not_null_stg_trips_fare_amount failed with 21,553 rows; the other 11 tests passed.
- raw_trips on 2024-01-20 has 108,768 rows, of which 21,553 (19.82%) have NULL fare_amount.
- raw_trips on 2024-01-19 and 2024-01-21 has zero fare_amount NULLs; total_amount and
  pickup timestamps are also non-NULL on 2024-01-20.

Suggested fix
Inspect the source file or ingest mapping for 2024-01-20 and restore/populate fare_amount
before rerunning the pipeline; do not simply weaken the not-null test.
```

## Quickstart

Requires Python 3.10 or newer. The pipeline runs without an API key; only the agent needs one.

```powershell
git clone https://github.com/Prathiyusha/Self-Diagnosing-Data-Pipeline.git
cd Self-Diagnosing-Data-Pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Get the data and run the pipeline:

```powershell
python src/prepare_data.py          # downloads about 50 MB, writes 31 daily files
1..31 | ForEach-Object { python src/ingest.py ("2024-01-{0:D2}" -f $_) }
python src/run_pipeline.py 2024-01-15
```

On macOS/Linux, load the days with `for d in $(seq -w 1 31); do python src/ingest.py 2024-01-$d; done`.

Break a day and let the agent diagnose it. Put `OPENAI_API_KEY=your-key` in a file named `.env` first (it is git-ignored):

```powershell
python src/inject_failure.py null_spike 2024-01-20
python src/run_pipeline.py 2024-01-20       # fails at dbt test
python src/agent.py 2024-01-20              # prints the diagnosis, saves runs/2024-01-20/diagnosis.md
python src/inject_failure.py reset 2024-01-20
python src/run_pipeline.py 2024-01-20       # reloads the clean day
```

Run the evaluation (about 15 to 25 minutes, a few cents of API cost):

```powershell
python src/run_eval.py --quick      # one scenario per failure type
python src/run_eval.py              # all 20 scenarios
```

## Project layout

```text
src/
  prepare_data.py     download one month of data, split into daily files
  ingest.py           load one day into DuckDB (safe to re-run)
  run_pipeline.py     ingest -> dbt run -> dbt test, with saved logs
  inject_failure.py   break a day's file in one of six ways, or reset it
  try_failures.py     demo: try all six failures on one day
  agent_tools.py      the agent's four tools and their descriptions
  agent.py            the diagnosis agent (tool-calling loop, report)
  run_eval.py         20-scenario evaluation
  check_api.py        checks that your API key works
taxi_dbt/             dbt project: staging view, daily mart, 12 tests
eval/                 saved evaluation results
```

## Design decisions

- **Safe re-runs.** Ingest deletes the day's rows and re-inserts them inside one transaction, so re-running a day never duplicates data, and a failed load keeps the previous rows.
- **Fail loudly on schema drift.** Rows are inserted by column name, so a renamed column raises an error instead of silently loading the wrong data.
- **A sandboxed agent.** The warehouse is opened read-only with file access disabled, only a single SELECT is accepted, the day under investigation is fixed by the code, and the loop stops after 10 model calls.
- **Repeatable failure injection.** Rows to corrupt are chosen by a hash, not by random numbers, so every run breaks exactly the same rows. The evaluation harness restores each day after its scenario.
- **Honest scoring.** If a failure slips past the pipeline's own checks, the harness reports it separately instead of counting it for or against the agent.

## Limitations

- **The benchmark is easy by design.** There are six failure types, one failure per run, and each leaves a distinct signature. The agent's prompt lists the same six categories that the scenarios use. A perfect score shows the system works on these cases. It does not show it handles failures it has never seen.
- **Same author for tests and prompt.** The scenarios and the agent's instructions were written together, so the results are in-distribution.
- **One run.** LLM output varies between runs, and this score comes from a single pass over the 20 scenarios.
- **Injected failures on real data.** The data is real, but the failures are simulated, and real incidents are messier.
- **Local only.** The pipeline runs on one machine and is not scheduled by an orchestrator yet.

## Roadmap

- GitHub Actions: run dbt tests and linting on every push
- Harder scenarios: subtle severities, two failures at once, and failures outside the six categories where the right answer is `other`
- Compare models and reasoning effort on accuracy, cost, and speed
- Repeat the evaluation several times to measure variance
- Schedule the pipeline with Airflow

## Data

NYC Taxi and Limousine Commission (TLC) Trip Record Data, yellow taxi trips, January 2024 (about 3 million trips).