# Agent evaluation: gpt-6-luna (effort: low)

Run on 2026-12-11 21:06. Each scenario breaks one day of the pipeline in a known way.

- **Root-cause accuracy: 6/6 (100%)**
- Right column (where it applies): 3/3 (100%)
- Right day: 6/6 (100%)
- Average tool calls per diagnosis: 2.3
- Total API cost: $0.0037

## By failure type

| Failure | Correct |
|---|---|
| renamed_column | 1/1 (100%) |
| null_spike | 1/1 (100%) |
| duplicates | 1/1 (100%) |
| missing_file | 1/1 (100%) |
| type_change | 1/1 (100%) |
| row_count_drop | 1/1 (100%) |

## Every scenario

| # | Injected | Day | Agent said | Result | Tool calls | Cost |
|---|---|---|---|---|---|---|
| 1 | renamed_column | 2024-01-05 | renamed_column | correct | 2 | $0.0004 |
| 2 | null_spike | 2024-01-08 | null_spike | correct | 2 | $0.0007 |
| 3 | duplicates | 2024-01-03 | duplicates | correct | 2 | $0.0007 |
| 4 | missing_file | 2024-01-09 | missing_file | correct | 2 | $0.0004 |
| 5 | type_change | 2024-01-07 | type_change | correct | 2 | $0.0004 |
| 6 | row_count_drop | 2024-01-11 | row_count_drop | correct | 4 | $0.0013 |