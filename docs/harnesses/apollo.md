# Apollo subject adapter

Install the coordinated Apollo and Core wheels with `alphadiana[apollo]`, then
select the `apollo` agent with exactly these configuration fields:

```yaml
agent:
  name: apollo
  config:
    config_path: /absolute/path/to/solver-recipe.yaml
    output_root: /absolute/path/to/solver-evidence
```

The recipe belongs to Apollo. Diana sends only the task ID and problem text to
`alphaapollo.execution.execute_problem` version 1. Attachments and a separately
supplied Diana sandbox are rejected because the current execution API cannot
honor them. Every invocation receives a fresh output directory, including repeats
of the same task ID. Diana's result store owns evaluation resume and rescoring;
Apollo's API does not replay a nonempty directory.

The adapter retains Apollo's canonical workflow record and every agent trajectory
in `AgentResponse.response_json`. Diana's normalized trace also exposes assistant
text, reasoning, tool calls and matched results. Unknown token usage stays absent;
it is never rewritten as zero. Actual Apollo distribution ownership/content and
Core content are recorded with each response. This is provenance, not a trusted
release signature or a protected-evaluation authorization.

Cancellation is cooperative through Apollo's `RunControl`; it does not promise a
hard deadline for an arbitrary model provider call. Apollo owns resource cleanup.
Failures preserve their original exception type and attach partial response and
checkpoint evidence. Incomplete workflows raise an attributable error instead
of becoming a valid scored attempt.

This in-process adapter enforces public input fields but does not isolate the
host filesystem or Python process. `strict_isolation=true` is rejected. Protected
holdout execution requires a separately validated runtime/container boundary;
removing gold from a task object alone is insufficient.
