# Agent evaluation: gpt-6-luna (effort: low)

Run on 2026-12-11 21:21. Each scenario breaks one day of the pipeline in a known way.

- **Root-cause accuracy: 20/20 (100%)**
- Right column (where it applies): 11/11 (100%)
- Right day: 20/20 (100%)
- Average tool calls per diagnosis: 3.1
- Total API cost: $0.0156

## By failure type

| Failure | Correct |
|---|---|
| renamed_column | 4/4 (100%) |
| null_spike | 4/4 (100%) |
| duplicates | 3/3 (100%) |
| missing_file | 3/3 (100%) |
| type_change | 3/3 (100%) |
| row_count_drop | 3/3 (100%) |

## Every scenario

| # | Injected | Day | Agent said | Result | Tool calls | Cost |
|---|---|---|---|---|---|---|
| 1 | renamed_column | 2024-01-05 | renamed_column | correct | 2 | $0.0004 |
| 2 | renamed_column | 2024-01-12 | renamed_column | correct | 2 | $0.0004 |
| 3 | renamed_column | 2024-01-18 | renamed_column | correct | 2 | $0.0004 |
| 4 | renamed_column | 2024-01-27 | renamed_column | correct | 2 | $0.0004 |
| 5 | null_spike | 2024-01-08 | null_spike | correct | 3 | $0.0009 |
| 6 | null_spike | 2024-01-14 | null_spike | correct | 3 | $0.0009 |
| 7 | null_spike | 2024-01-22 | null_spike | correct | 3 | $0.0009 |
| 8 | null_spike | 2024-01-29 | null_spike | correct | 5 | $0.0015 |
| 9 | duplicates | 2024-01-03 | duplicates | correct | 5 | $0.0015 |
| 10 | duplicates | 2024-01-16 | duplicates | correct | 5 | $0.0015 |
| 11 | duplicates | 2024-01-25 | duplicates | correct | 5 | $0.0014 |
| 12 | missing_file | 2024-01-09 | missing_file | correct | 2 | $0.0004 |
| 13 | missing_file | 2024-01-19 | missing_file | correct | 2 | $0.0004 |
| 14 | missing_file | 2024-01-30 | missing_file | correct | 2 | $0.0004 |
| 15 | type_change | 2024-01-07 | type_change | correct | 2 | $0.0004 |
| 16 | type_change | 2024-01-21 | type_change | correct | 2 | $0.0004 |
| 17 | type_change | 2024-01-28 | type_change | correct | 2 | $0.0004 |
| 18 | row_count_drop | 2024-01-11 | row_count_drop | correct | 5 | $0.0014 |
| 19 | row_count_drop | 2024-01-24 | row_count_drop | correct | 5 | $0.0009 |
| 20 | row_count_drop | 2024-01-31 | row_count_drop | correct | 3 | $0.0008 |