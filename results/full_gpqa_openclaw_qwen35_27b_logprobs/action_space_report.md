# Action Space Analysis: full_gpqa_openclaw_qwen35_27b_logprobs

## Dataset Caveat

| Field | Value |
| --- | ---: |
| Run ID | `full_gpqa_openclaw_qwen35_27b_logprobs` |
| Expected Samples | 198 |
| Written Records | 92 |
| Valid Scored | 41 |
| Error Records | 51 |
| Missing Samples | 106 |

This run is incomplete; missing samples are reported separately and are not silently converted into model failures.
The current strongest run is incomplete when expected samples exceed written records, so reliability claims must cite coverage.

## Reliability Metrics

| Metric | Value |
| --- | ---: |
| Observed Valid Accuracy | 0.0000 |
| Expected-Sample Accuracy | 0.0000 |
| Coverage | 0.4646 |
| Pass@k | 0.0000 |
| Avg@k | 0.0000 |
| Pass^k Available | False |
| Pass^k | n/a |

## Cluster Views

### valid_scored_only

- Method: `scipy.linkage.average`
- Distance: `euclidean`
- Rows: 41
- Feature Columns: answer_length, has_logprobs, n_tokens, entropy_mean, entropy_p90, entropy_max, top1_mean_prob, wall_time_sec, completion_tokens

| Cluster | Rows | Score Status | Correctness | Entropy Mean Avg | Exemplars |
| --- | ---: | --- | --- | ---: | --- |
| 1 | 3 | valid_scored=3 | False=3 | 0.3806 | `gpqa_10`, `gpqa_18`, `gpqa_28` |
| 2 | 6 | valid_scored=6 | False=6 | 0.2720 | `gpqa_9`, `gpqa_20`, `gpqa_21` |
| 3 | 31 | valid_scored=31 | False=31 | 0.2654 | `gpqa_0`, `gpqa_1`, `gpqa_2` |
| 4 | 1 | valid_scored=1 | False=1 | 0.2293 | `gpqa_6` |

### all_records_status

- Method: `scipy.linkage.average`
- Distance: `euclidean`
- Rows: 92
- Feature Columns: answer_length, has_logprobs, n_tokens, entropy_mean, entropy_p90, entropy_max, top1_mean_prob, wall_time_sec, completion_tokens

| Cluster | Rows | Score Status | Correctness | Entropy Mean Avg | Exemplars |
| --- | ---: | --- | --- | ---: | --- |
| 1 | 51 | runtime_error=51 | None=51 | 0.0000 | `gpqa_0`, `gpqa_1`, `gpqa_2` |
| 2 | 3 | valid_scored=3 | False=3 | 0.3806 | `gpqa_10`, `gpqa_18`, `gpqa_28` |
| 3 | 37 | valid_scored=37 | False=37 | 0.2665 | `gpqa_0`, `gpqa_1`, `gpqa_2` |
| 4 | 1 | valid_scored=1 | False=1 | 0.2293 | `gpqa_6` |

## Output Files

| Artifact | Path |
| --- | --- |
| clusters_json | `full_gpqa_openclaw_qwen35_27b_logprobs/action_space_clusters.json` |
| features_csv | `full_gpqa_openclaw_qwen35_27b_logprobs/action_space_features.csv` |
| reliability_json | `full_gpqa_openclaw_qwen35_27b_logprobs/action_space_reliability.json` |
| report_md | `full_gpqa_openclaw_qwen35_27b_logprobs/action_space_report.md` |
