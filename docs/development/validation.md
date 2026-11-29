# Structural validation

Use the qualified Python 3.10 and 3.13 environments without changing shared
installed dependencies. If prerequisites are missing, create an isolated
environment and record its Python version, provider artifacts and dependencies.
Run from the checkout for source tests. Add both companion source roots to
exercise the installed namespaces before building wheels:

```sh
export PYTHONPATH="$PWD:$PWD/extensions/bio/src:$PWD/extensions/robotics/src"
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q -p no:cacheprovider tests
python -m pytest --collect-only -q tests
ruff check alphadiana tests install scripts
```

Record the actual command, source SHA, environment inventory, JUnit results,
external prerequisites and any existing lint baseline. Compare node IDs through
the explicit old/new test-file mapping; a renamed path is not a removed test.
Focused structural gates are `tests/contracts`, the harness capture/native
ownership tests under `tests/unit/harness`, and the integration layer/installer
contracts. The source-installer contract tests use a synthetic approved bundle.
For installed qualification use the actual selected provider combination.

Build a wheel from the frozen source and install it non-editable into a fresh
environment with the approved Core artifact. Outside the checkout, validate
canonical installed provenance, public aliases, packaged native bridge/prompt
resources, the deterministic example and applicable contract suites. Installed
checks must not inject a source checkout or sibling `PYTHONPATH`.

## Full CPU test prerequisites

Use a complete Python installation with `venv` and `ensurepip`. The offline
installer tests create a separate pip-seeded environment. A minimal Debian
Python installation without `ensurepip` cannot exercise that contract. Install
a complete interpreter in the user workspace rather than changing those tests.

Use coordinated Core, CLI, GUI and Apollo artifacts from the source revisions
recorded in `artifacts/combination.json` (retained in the development repository).
Check wheel hashes against that manifest when qualifying the approved bundle.
A matching package version alone does not establish artifact identity. Record
source revisions and new hashes separately for wheels rebuilt from pinned source.
Do not label rebuilt wheels as the approved carrier artifacts.

The observation and workspace suites require `alphacore.trace_encoding` and
`alphacore.generation.response_identity`. Full CPU collection also requires
the Bio companion dependencies, including `anndata` and `scikit-learn`, plus
`numba` from its `bio-statistics` extra. Workspace tests use
`openai>=2.54,<4`, as declared by the `workspace` extra. Provision these
prerequisites before collection; do not exclude files to conceal missing dependencies.

```sh
python -m ensurepip --version
python -m pip --version
python -c "import anndata, numba, sklearn"
python -c "import alphacore.trace_encoding, alphacore.generation.response_identity"
python -m pytest --collect-only -q tests
```

Optional model training, external datasets, live services and native containers
retain their existing opt-in tests. A passing CPU suite does not qualify those
runtimes.

## Verify repository changes

Use the [structure preferences](structure.md) and the package map to identify the
affected entry points. For each case, record the input, expected observable
behavior and cleanup. Run the smallest reproduction first when fixing a
regression. Keep Java/Lean model checks, installed-wheel comparisons and
observed runtime results separate in the evidence.

### Feature map

| Feature and owner | Setup and action | Pass condition and evidence |
| --- | --- | --- |
| Saved results and re-export · Diana `results`, Core CLI | Install the two Diana wheels and matching approved Core packages. Run Core `validate` on the fixture config and an invalid concurrency override. Read and rescore one identical saved input per installation and run installed `analyzer`. | Compare command output and exit codes, failure types and messages for missing or malformed records, task identity, order, scores, report data and actual SVG bytes. Reopen the sidecar named by the receipt. Verify the report source and unchanged input bytes. The same-score control must detect a changed task ID. |
| Review rubric · Diana `results/review`, Core GUI provider | Driver opens separate Core app lifespans. Write a rubric through the HTTP route, replay, provoke a request conflict, then close and reopen. Each version also opens a copy of the other's SQLite file. | Successful replay returns the committed row. A changed replay gets HTTP 409 and leaves exactly one rubric. Both database directions return the same rubric. Preserve observations and both workspaces. |
| Job ownership · Diana `services/evaluation` | JobManager tests hold workers at a known point. TLC explores two services, two run IDs and three submissions. | Cancelled workers retain ownership until drain. A retry for the same active run is rejected, while a distinct run can start. The early-release TLC variant must produce a counterexample. Preserve test and TLC logs. |
| Latest persisted attempt · Diana `results.statistics` | Build the Lean reference and run it on short sequences of repeated task and sample keys. Drive the Python selector with the same sequences. | The latest attempt wins, with keys returned in first-seen order. Preserve the Lean proof log, inputs and comparison result. |
| Inspect and cancel jobs · Core GUI `/jobs` and Diana provider | Start the installed local Core service with two saved jobs and a CPU worker fixture. Wait for `/api/jobs` and submit a third job through the HTTP API. Open, close and reload log drawers in Chromium and cancel the running job through the visible confirmation. | The trace must show both correct log drawers after reload and the selected job cancelled. Check the worker drained through HTTP and the change reached `.jobs.json`. Preserve the trace, screenshots and service log. The swapped-log control must report the job identity property. |

### Run and record

Create independent environments with the same Python minor version and pinned
Core artifacts. Install Diana wheels built from the exact revisions under
review. Pass each built wheel to the driver to check the installed package
files directly against the wheel. The existing interpreter-only invocation
supports prepared environments and records which wheel checks were supplied.
The recorded control for the saved-run comparison is Diana `57053039`. Use distinct
fresh output paths outside the source tree. Keep the reports through review
and remove fixture directories when the evidence is archived. Each driver
returns failure if its required check cannot complete.

```sh
python scripts/validation/compare_saved_runs.py \
  --base-python "$BASE_PYTHON" --base-wheel "$BASE_WHEEL" \
  --candidate-python "$CANDIDATE_PYTHON" --candidate-wheel "$CANDIDATE_WHEEL" \
  --historical-python "$HISTORICAL_PYTHON" --historical-wheel "$HISTORICAL_WHEEL" \
  --output "$EVIDENCE/migration"
python -m pytest -q tests/contracts/test_saved_run_migration.py \
  tests/contracts/test_structure_owners.py \
  tests/unit/services/evaluation/test_service_ownership.py
python tests/models/check_evaluation_job.py \
  --tlc-jar "$TLA2TOOLS_JAR" --output "$EVIDENCE/tlc"
"$CANDIDATE_PYTHON" -I tests/proofs/latest_attempt/check_latest_attempt.py \
  --output "$EVIDENCE/lean"
"$CANDIDATE_PYTHON" -I tests/ui/check_evaluation_jobs.py \
  --bombadil "$BOMBADIL" --chrome "$CHROME" --output "$EVIDENCE/browser"
"$CANDIDATE_PYTHON" -I tests/ui/check_evaluation_jobs.py \
  --bombadil "$BOMBADIL" --chrome "$CHROME" --output "$EVIDENCE/wrong-log" --wrong-log
```

Use [TLA+ tools v1.7.4](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4),
the checked-in [Lean 4.19.0](https://github.com/leanprover/lean4/releases/tag/v4.19.0)
toolchain, and [Bombadil 0.8.0](https://github.com/antithesishq/bombadil/releases/tag/v0.8.0)
with Chromium. The browser runner verifies that it and its fixture server load
the same candidate installation. It binds the server and debugging port to
loopback and stops both child processes. Use `bombadil browser inspect` to open
the saved trace offline. Rerun the driver with a fresh output directory for a
new exploration. Exact replay with `--reproduce` requires a live dashboard,
browser debugging endpoint and matching initial fixture state. The
`--wrong-log` run passes only when the intended property has a violation.

Compare typed JSON fields and list order, bytes where encoding is part of the
output, and physical paths resolved by published receipts. Only normalize
documented fields such as the per-installation scratch root and timestamps
validated against their operation. A checksum provides provenance. The
migration gate checks the resolved input, the content a downstream reader
consumes and the resulting side effects.

Record the commits and wheel versions, commands, input, expected and observed
results, evidence path, and duration. Report failures and unrun checks with
their reason. Label fixture, saved-input and real end-to-end results using the
scope that was run. The Lean theorem covers the reference algorithm. TLC's
claims are bounded by the configured model. The Python and browser drivers
record their own observations. Model inference, external judges, Apollo and
Hebe integrations require their corresponding live acceptance paths when
those contracts change.

### Companion wheel ownership

Build the wheels from a clean source snapshot. Set `WHEEL_DIR` to that wheel
directory and `CORE_WHEEL` and `CLI_WHEEL` to the approved Core wheels. Use an
interpreter with pip and the test dependencies available, including the Bio
and MCP libraries. Use `--dependency-path` for extra dependency-only site
directories. Run:

```sh
python scripts/validation/check_extension_wheels.py \
  --core "$CORE_WHEEL" --cli "$CLI_WHEEL" \
  --diana "$WHEEL_DIR"/alphadiana-*.whl --bio "$WHEEL_DIR"/alphadiana_bio-*.whl \
  --robotics "$WHEEL_DIR"/alphadiana_robotics-*.whl --output "$EVIDENCE/extensions"
```

The driver checks disjoint installed files, the old Apollo serialized name, the
installed CLI catalog and the three legacy Bio module commands. It runs a
deterministic public example with the base alone and reads packaged robotics
catalogs with the robotics extension. It leaves logs and the fixture results in
the selected evidence directory. Pass `--previous-diana` with a monolithic wheel to check an in-place
upgrade to both companions. Native simulator and external model acceptance
use their own profiles.

## Bounded live execution and saved-result readback

Use the [API acceptance matrix](../../configs/acceptance/api/README.md) with
its pinned tasks and runtime prerequisites. Supply your own provider URL,
credential and model through the documented `AD_ACCEPTANCE_*` variables. Use
new output directories per provider and freeze the candidate, package versions,
resolved config and dataset identities. Never substitute pins after a mismatch.

Run `scripts/validation/validate_api_matrix.py` with the selected manifest and
retain its receipts, canonical JSONL, task views, lifecycle and artifact tree.
Check every planned `(task_id, sample_index)` exactly once. A valid scored zero
is an executed answer; a missing or invalid attempt is not. A nonzero exit
requires diagnosis and retention of the failed attempt before another run.

Reopen the saved JSONL with [analysis](../analysis/saved-run-analysis.md) in a
fresh export directory. Read `report.json` and `export.json`, including coverage
and missing evidence. Default analysis makes no new solver calls. Explicit
`--judge` analysis sends saved evidence to the chosen provider and makes new
model calls; retain its annotation cache and provenance separately. An absent
entropy plot can mean no captured probabilities, rather than an execution error.

A small matrix is functional acceptance, not full benchmark evaluation. Keep
provider and hardware-specific observations in dated records; do not copy them
into current setup requirements. Container/native paths need their actual runtime
checks in addition to API execution.
