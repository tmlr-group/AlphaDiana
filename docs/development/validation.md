# Structural validation

Use the approved Python 3.10 and 3.13 environments without changing their
installed dependencies. Run from the checkout for source tests. Add both companion source roots to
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
contracts. Installer artifact tests require `ALPHA_ARTIFACT_TEST_BUNDLE` pointing
to the approved bundle; they must not silently fetch a different combination.

Build a wheel from the frozen source and install it non-editable into a fresh
environment with the approved Core artifact. Outside the checkout, validate
canonical installed provenance, public aliases, packaged native bridge/prompt
resources, the deterministic example and applicable contract suites. Installed
checks must not inject a source checkout or sibling `PYTHONPATH`.

Historical server evidence remains bound to its original source and wheel hashes.
This structural change requires new Mac qualification. Deferred GPU/container,
ordinary Pi, Hebe numeric, training and Codex profiles are not executed or claimed
by these checks; their issues retain the explicit owner decisions.

## Structure migrations

Use the [structure preferences](structure.md) and the package map before editing.
Capture the entry point, input, expected observable behavior and cleanup for
each case. Run the smallest reproduction first if the work fixes a regression.

1. Use `improve-codebase-architecture` to trace dependencies and compare the
   paths a reader follows before and after. Record actual consumers.
2. Use `codebase-design` to specify the owning module, public method, supported
   inputs, ordering, errors and side effects. Reuse an existing boundary.
3. Use `write-clear-code` to implement the smallest coherent move. Make repeated
   errors hard to express with the API, types or a focused check. Point the
   diagnostic to the supported entry point and fix examples that teach the error.
4. Use `code-review` on a fixed base and head. Review Spec against the feature
   map and Standards against the package contracts. Give reviewers the same
   commands and inputs. Record an independent navigation exercise before
   claiming a measured improvement in discoverability.

Run the checks below in a single review before promoting them to CI. Keep model
checking, executable reference comparisons and observed user outcomes visible
as separate results. Any future publication automation must use the existing
approval and release flow.
[Lauren Tan's talk](https://ai.engineer/talks/O_zcc6Xl12g-all-code-is-slop-except-mine) ·
[pstack verification workflow](https://github.com/cursor/plugins/blob/main/pstack/skills/create-verification-skill/SKILL.md)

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
The historical control is Diana `57053039`, before #329. Use distinct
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
