# Pi contract examples

The JSON examples show rollout, cancellation and training requests and
outcomes for the Pi harness.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`pi-grpo-group.json`](pi-grpo-group.json) | JSON resource with `schema`, `plan`, `samples` fields. |
| [`pi-rollout-evaluation.json`](pi-rollout-evaluation.json) | JSON resource with `task_id`, `sample_index`, `run_id`, `benchmark_name` fields. |
| [`pi-rollout-failure-cancellation.json`](pi-rollout-failure-cancellation.json) | JSON resource with `task_id`, `sample_index`, `run_id`, `benchmark_name` fields. |
| [`pi-training-episode-request.json`](pi-training-episode-request.json) | JSON resource with `round_id`, `policy`, `task_ids`, `group_size` fields. |
| [`pi-training-episode-result.json`](pi-training-episode-result.json) | JSON resource with `schema`, `tokens_native`, `trajectory_complete`, `round_id` fields. |

## Reading and maintaining this section

- These harness examples support the parent procedure. Read its prerequisites and input/output contract before adapting a snippet.
- A snippet illustrates the declared path; qualification requires running that path in the intended environment.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](../../development/release-documents.md); navigation alone does not define package contents.

Parent guide: [Harnesses Overview](../README.md).
