# Python API

AlphaDiana's Python API uses the same component registries, configuration validator,
Runner, session lifecycle, scoring, and result store as the CLI. It does not replace
native harness control loops.

## Run OpenCode on three AIME tasks

Use the `analysis,benchmarks,agents` candidate wheel profile described in
[Installation](installation.md). Add `cli` for command examples. Figure export
requires `analysis`; the Python API does not require the dashboard. Set `OPENAI_BASE_URL`,
`OPENAI_API_KEY`, and `OPENAI_MODEL_NAME` for your existing model service.
The example uses one sample per task, the default `results/` directory,
and OpenCode's default execution settings.

### Build the OpenCode controller image

With a working Podman installation, run this command from the repository root:

```bash
podman build \
  -f alphadiana/harness/opencode/deploy/Containerfile.podman-controller \
  -t localhost/alphadiana-opencode-podman:latest \
  alphadiana/harness/opencode/deploy
```

This builds a local container image from [`Containerfile.podman-controller`](../../alphadiana/harness/opencode/deploy/Containerfile.podman-controller). The recipe starts from Ubuntu 22.04 and installs Node.js 22, OpenCode **1.3.2**, and task tools. The final directory supplies the build context; `-t` assigns the image name `localhost/alphadiana-opencode-podman:latest`.

Use that same image name in `controller_image` below. OpenCode runs inside this controller and calls the configured model endpoint for inference. See the [Podman setup guide](../harnesses/podman-runtime-readiness.md) for runtime checks.

### Run and analyze

```python
import alphadiana as ad

# Select the agent harness and the problems to evaluate.
agent = ad.agent(
    "opencode", version="1.3.2", controller_mode="podman",
    controller_image="localhost/alphadiana-opencode-podman:latest",
)
data = ad.dataset("MathArena/aime_2026", benchmark="aime", max_tasks=3)
scorer = ad.scorer.create("numeric")

# Run the agent and save its answers, scores, and execution traces.
artifacts = ad.runner(run_id="aime_opencode_demo").compute(
    agent=agent, data=data, scorer=scorer,
)

# Analyze the saved run and export tables and figures.
ad.analyzer(artifacts).export("figures/aime_opencode_demo")
```

Results and execution evidence are saved under `results/`. The final line performs offline analysis and exports tables and PDF/SVG/PNG figures.

`OPENAI_MODEL_NAME` supplies the execution model when `model` is omitted.
Explicit agent settings take precedence. Each harness keeps its own provider
and gateway boundary.

`export()` defaults to PDF, SVG and PNG; `formats` is an optional override.
Execution and structured analysis do not import Matplotlib. Figure exports
contain `report.json`, source hashes, coverage, plotted data, and `export.json`.
Use a new export directory to preserve earlier evidence.

The default renderer uses gray/blue bars, light grids, and thin axes. It uses
installed Arial, then Arimo, then DejaVu Sans. PDF/SVG are vector exports;
PNG is a review preview. All formats retain the same measured data.

### DirectLLM alternative

For the sandbox-free baseline, replace the agent with
`ad.agent("direct_llm", version="1.0")` and choose a separate run ID.
Use checked-in YAML presets through the CLI when reproducing sampling, thinking,
and logprob settings beyond the API defaults.

The [API acceptance configurations](../../configs/acceptance/api/README.md) provide
28 explicit benchmark/harness combinations. Execute a configuration through the
existing CLI or validation driver; reopen and analyze its artifacts separately.
Model service setup and container installation remain explicit prerequisites.

For a local pipeline check, run:

```bash
python -m pytest -q tests/unit/api/test_api_pipeline_demo.py
```

This uses the actual DirectLLM client against a local HTTP fixture with three
scripted answers. It checks execution, persistence, reopening, rescoring without
another solver call, rerunning without replacing earlier evidence, and PDF/SVG/PNG
exports. Answers, usage and probabilities are synthetic; this does not validate a
real model, the seven-benchmark matrix, native containers or semantic annotations.

## CLI equivalents

Install the CLI profile from [Installation](installation.md) and use the
same endpoint and controller image as above. From the repository root:

```bash
alphadiana validate configs/examples/aime2026_opencode.yaml
alphadiana compute configs/examples/aime2026_opencode.yaml
alphadiana analyzer results/aime_opencode_cli.jsonl --output-dir figures/aime_opencode_cli
```

The YAML component sections are `agent`, `data`, `scorer` and optional `env`,
matching `compute(agent=..., data=..., scorer=...)` and `runner(env=...)`.
Run controls stay at the YAML top level or on `ad.runner(...)`.
Legacy `run`, `benchmark` and `sandbox` spellings remain supported.

For structured measurements only, omit `--output-dir`, equivalent to `ad.analyzer(...).compute()`.
For comparisons, pass multiple JSONL paths, equivalent to a list of sources in Python.
Use `--judge` for `judge=True` and `--formats svg` for `formats=("svg",)`.

## Explicit composition

Factories return typed component specifications. Options are copied into the
existing `ExperimentConfig`; specify run-wide options on `runner`, component
options on their factories. Supplying conflicting configuration raises an error.
Choose environments explicitly, for example `ad.environment("podman", image=...)`,
and pass them as `ad.runner(env=...)` where the selected harness supports an
external environment. Native runtimes that own their containers retain that policy.

The API keeps three boundaries explicit:

- `ad.scorer.create(...)` preserves the existing `alphadiana.scorer` Python package
  and all downstream submodule imports. `alphadiana.api.scorer(...)` is also a factory.
- Dataset hub paths require `benchmark=` to select their schema adapter; unknown
  schemas are not guessed from names.
- Harness versions are explicit `version=` values. A version is configuration
  provenance, not an installer or automatic guarantee that a binary matches it;
  validation must record actual runtime versions. Environment backends must name
  a registered backend, not an ambiguous `sandbox` or an unsupported Docker alias.

Custom components register through `BenchmarkRegistry`, `AgentRegistry`,
`SandboxRegistry`, and `ScorerRegistry`. No public-API routing table needs editing.
Existing CLI/YAML configurations and imports remain supported.

`strict_report=True` also applies to Python execution: missing or invalid results
raise an exception after runtime cleanup, with the retained evidence path. Without
strict mode, a partially successful run remains inspectable through `Artifacts`.

## Reopen and rescore

```python
import alphadiana as ad
from alphadiana.results.artifacts import Artifacts

saved = Artifacts("results/aime_opencode_demo.jsonl")
all_attempts = saved.records(latest=False)
rescored = saved.rescore(ad.scorer.create("numeric", tolerance=1e-6))
```

The latest attempt for each task/sample is used for analysis; failures are not
hidden by preferring older successes. Rescoring writes a new JSONL, preserves the
original file, and records the source hash and original score. It never runs the
agent. Malformed JSONL is rejected rather than silently losing observations.

New result records carry an `artifact_manifest.attempt_id` and reference retained
copies of their trace, native files and probability files. Repeating the same
task/sample cannot replace those copies. Historical task/sample paths remain
latest-view copies for older scripts, so retention uses additional disk space.
Use declared references (`saved.file(record, key)`) to inspect a particular attempt.
Already-overwritten files from older runs cannot be recovered by this change;
archive legacy runs before reusing their run IDs.

A returned rescore judgment replaces an earlier scoring error, whether the new
answer is correct or incorrect. The original error is retained in
`rescoring.original_error`, alongside the original score status and score
metadata. Solver/provider failures remain disqualifying, and the source files
are unchanged. For Terminal-Bench replay, the fresh verifier result determines
verifier validity while retaining those solver failures.

Environment-backed scorers require `allow_environment=True`. SWE-bench rebuilds
its verifier environment from the saved task and predicted patch through the
existing official scorer. Terminal-Bench runs must opt into
`retain_verifier_snapshot=True` in their agent configuration. This retains a local
immutable container image before verification; keep that image and the original
verifier files while rescoring is required. Replay checks image identity and the
verifier digest, uses fresh logs, runs only the verifier, and cleans up its runtime.
Missing snapshots or changed verifier inputs fail explicitly. Snapshot images are
private execution evidence, not public report assets.

For native `terminus2`, also set `python_executable` to the Python executable of
your Harbor installation. With `retain_verifier_snapshot=True`, its native
pre-verification callback captures the Docker task state; Harbor still owns the
solver, verifier and container lifecycle. Other Harbor environment backends are
rejected for snapshot capture. The existing replay path restores the retained
image and invokes only the verifier.

## Analyze saved evidence

For built-in measurements, custom plugins, model judgments and figure exports,
see [saved-run analysis](../analysis/saved-run-analysis.md).

## Native OpenClaw images

Image-bearing OpenClaw tasks use its native `/v1/responses` endpoint. The pinned
2026.3.2 Chat Completions endpoint extracts text only and has a 1 MiB body limit.
The adapter preserves base64 image bytes and uses native OpenResponses image
source objects, retaining the completed native response alongside the canonical
projection. Failed/incomplete responses remain errors even if partial text was
streamed. Text-only requests retain their existing Chat Completions path.
Managed gateways enable Responses by default (`responses_enabled: false` can
disable it); external gateways must enable that endpoint to accept images.
