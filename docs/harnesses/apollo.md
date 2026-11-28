# Apollo subject adapter

Install the coordinated Apollo and Core wheels with `alphadiana[apollo]`, then
select the `apollo` agent with exactly these configuration fields:

```yaml
agent:
  name: apollo
  version: execution-api.v1
  config:
    config_path: /absolute/path/to/solver-recipe.yaml
    output_root: /absolute/path/to/solver-evidence
```

The recipe belongs to Apollo. Diana sends only the public task ID and problem
to `alphaapollo.execution.execute_problem` version 1. Every invocation receives
a fresh output directory and separate external-runtime workspaces, including
repeats of the same task ID. A recipe's shared `workspace_root` is replaced with
an invocation-owned location. A separately supplied Diana sandbox is rejected.
Diana's result store owns evaluation resume and rescoring;
Apollo's API does not replay a nonempty directory.

Public statement images (including ALE-Bench images) are copied into the selected
agent's `public-assets/` workspace directory through Apollo's existing
`WorkflowWorkspaceBinding`. The public problem includes the generated relative
paths, MIME types, sizes and SHA-256 digests so a tool-capable solver can inspect
them. The adapter never sends the task's benchmark metadata or ground truth to
Apollo. Files use generated names rather than attachment keys; Runtime owns
workspace cleanup, including failures. Changed files are rejected before a later
solver invocation.

Image delivery requires an Apollo build whose `execute_problem` accepts
`workspace_binding`, exactly one external agent runtime, `environment: none`,
and an image-capable `read` tool. The adapter accepts PNG, JPEG, WebP and GIF,
up to 32 images / 32 MiB per task, with explicit MIME entries. Unsupported or
malformed attachments fail before agent execution. Existing text-only calls
remain compatible with older version-1 providers.

For a one-task ALE public evaluation use
[`configs/examples/ale_apollo.yaml`](../../configs/examples/ale_apollo.yaml).
Supply an Apollo **solver-only** recipe: Diana owns the benchmark and scorer.
The output of Apollo's `prepare_math` contains its own verifier, task IDs and
iteration controls and is not a solver-only recipe for this adapter.
Apollo's ALE launcher writes one, together with a matching Diana experiment:
`python examples/math/ale_bench/run.py --deployment <deployment.json> --route diana
--task ahc027 --output <new dir>` (from an AlphaApollo checkout; see its
`examples/math/ale_bench/README.md`). It writes `solver.yaml` and `diana.yaml`;
run `alphadiana run <new dir>/diana.yaml`. To write a recipe by hand, start from
that generated `solver.yaml`. Apollo requires all of the top-level keys `version`,
`workflow`, `dataset`, `runtimes`, `verifiers`, `environment` and `output`, even
those this adapter does not use: `dataset` must be present although Diana
supplies the problem, and `verifiers` is an empty mapping (`{}`). The workflow
has a single agent step marked `output: true` and no transitions.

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
