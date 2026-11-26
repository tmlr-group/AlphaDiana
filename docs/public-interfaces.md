# AlphaDiana integration interfaces

AlphaDiana owns prepared datasets, benchmark task projection, evaluation
admission, scoring, run recovery, and evaluation evidence. Install provider and
consumer packages from the same reviewed combination and retain their source
and artifact identities with each result.

## Core foundation and operator clients

AlphaDiana 0.2.4 installs with `alphacore>=0.1.4,<0.2`. Diana uses Core's
generation, process and container ownership, file leases, and installed-package
identity. Diana supplies the harness, evaluator policy, filesystem roots, and
record schemas. Core does not import Diana to use the foundation mechanisms.

The independently installed Core CLI calls
`alphadiana.command_api.COMMAND_API_VERSION == 1`. It supplies a YAML path and
optional nested overrides to `load_config`, and renders the validation,
preflight, and evaluation results. Diana raises a `ConfigValidationError`,
`BenchmarkPreflightError`, or `RuntimePreflightError` when the corresponding
gate fails. Once a runner is constructed, Diana tears it down after setup or
execution. For a read-only config check, use:

```python
from alphadiana.command_api import load_config, validate_config

check = validate_config(load_config("evaluation.yaml", overrides=["max_concurrent=1"]))
if check.errors:
    raise ValueError("\n".join(check.errors))
```

The Core GUI loads `alphadiana.evaluation_service.api.DASHBOARD_API_VERSION == 1`
and constructs a `DashboardService` with the operator's results and configs
directories. Diana owns job IDs, durable admission, logs, cancel and resume.
Cancellation drains workers before releasing their run ownership. A restart
restores job metadata and completed evidence. An uncertain previous dispatch
requires review before another attempt can be admitted.

## Evaluate an Apollo workflow

Install the compatible Apollo wheel using Diana's `apollo` extra. The Diana
`apollo` harness loads the caller's Apollo recipe and requires
`alphaapollo.execution.EXECUTION_API_VERSION == 1`. It calls `execute_problem`
with a public task ID, problem text, and a new output directory. Apollo returns
an `ExecutionResult` with the answer, workflow outcome, trajectory path, and
available usage. Diana retains the canonical trajectory and workflow in
`alphadiana.apollo-response.v1`, and scores the answer in its own run record.

```python
import alphadiana as ad

artifacts = ad.runner(run_id="apollo-arithmetic", output_dir="evaluation").compute(
    agent=ad.agent(
        "apollo", version="execution-api.v1",
        config_path="solver.yaml", output_root="solver-evidence",
    ),
    data=ad.dataset("custom", problems=[{"id": "sum", "problem": "Return 2 + 3", "answer": "5"}]),
    scorer=ad.scorer.create("numeric"),
)
(record,) = artifacts.records()
```

This requires a runnable Apollo `solver.yaml` and its configured model provider.
Diana allocates a fresh invocation path. Apollo writes its execution evidence
there and handles runtime cleanup and cancellation. Diana can reopen completed
evaluation records without dispatching Apollo again. Failed or incomplete
execution can retain partial trajectory evidence and remains unscored.
The in-process harness refuses attachments, a separate Diana sandbox, and strict
isolation. Use a validated isolation profile for protected evaluator data.

Apollo's data-preparation wrappers use
`alphadiana.data_preprocess.command_api.PREPARATION_API_VERSION == 1`.
`get_builder("prepare_deep_research")` and
`get_builder("prepare_deep_search")` return the corresponding dataset modules,
which own schema, conversion, and persistence. An unregistered builder name
raises `ValueError`.

## Supply evaluation evidence to Hebe

Hebe binds an approved Diana package and configuration to its evaluation request.
Its worker invokes the Diana runner and reads the resulting per-attempt JSONL and
run manifest. The manifest declares the expected task IDs and sample count.
Result rows carry task ID, sample index, score status, and available scores and
evidence. Hebe binds the rows to the requested execution identity and validates
coverage before using scores. `valid_scored` is the measured-score status.
Provider or verifier failures can retain evidence for diagnosis.

Diana's one-task diagnostic API is
`alphadiana.workflows.single_rollout.run_single("evaluation.yaml", task_id="sum")`.
It creates one fresh run, returns a compact verdict with references to Diana's
saved evidence, and refuses occupied run paths. Use the existing run artifacts
for readback. Submit a distinct identity for a fresh measurement of a different
candidate. Diana owns result interpretation and benchmark validity. Hebe owns
search feedback, independent promotion decisions, candidate lineage and replay
records.

Hebe's native integrations check the version of `alphadiana.harness.native` for
Pi/DeepSeek runtime validation and owned cleanup. Native training capture uses
`alphadiana.harness.capture.NATIVE_CAPTURE_API_VERSION == 1`. The producer
retains the capture with the harness response. To validate an existing payload:

```python
from alphadiana.harness.capture import NATIVE_CAPTURE_API_VERSION, TrainingCapture

assert NATIVE_CAPTURE_API_VERSION == 1
capture = TrainingCapture.from_dict(payload)
```

The parser checks the capture structure. The consumer verifies the intended
runtime, policy and model identities before use. An execution lease is reclaimed
through its exact recorded identity. Capture is independent of scoring, and
protected evaluation evidence stays with its authorized evaluator.
