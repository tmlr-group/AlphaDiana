# Issue 139 final ownership migration

The root `alphadiana/` package remains stable. Evaluation service, execution
workflows, data preparation, analysis and result ownership remain in their
already canonical packages. This final slice completes the remaining adapter,
native evidence, composition and repository navigation moves.

| Before | Canonical owner | Compatibility |
| --- | --- | --- |
| `harness.apollo` | `integrations.apollo.adapter` | Same module/class; optional provider stays lazy |
| `_internal.capture_records`, `native_capture`, `capture_endpoint` | `harness.capture.records`, `producer`, `endpoint` | Same module and trusted pickle names; unchanged public reader/version |
| `_internal.native_*`, `container_agent_runtime` | `harness._native` | Exact Python module aliases; supported `harness.native` unchanged |
| `_internal.deploy` | `_native/deploy` | Private packaged bridge resources move with runtime; in-repo users updated |
| `workflows.components` | Capability registries and `workflows.setup.components` | Old workflow/engine modules remain exact aliases; shared state |
| `workflows.observations` | `measurement.observations` | Both workflow and engine aliases retained |
| `scripts/setup`, `installation.sh` | `install/setup`, `install/develop.sh` | Old entries forward; state and activation paths retained |
| `configs/{macro_runs,micro_runs,robotics}` | `configs/experiments/` | Regular-file compatibility snapshots preserve exact historical YAML bytes; contract tests enforce equality |
| `tests/<domain>` | `tests/unit/<domain>` | Imports/relative paths updated; no duplicated discovery |

The [machine-readable manifest](issue-139-final-layout.json) records individual
moves, retained facades, removal decisions and test inventories. No old public
facade is deleted solely to match a diagram. `benchmarks` and `data_preprocess`
remain distinct; reference assets and historical reports retain their ownership.
No empty placeholder directories are introduced. Examples are executable public
API clients, while configurations continue to describe real experiments.

Result schemas, capture sidecars, command IDs, scoring policy, registration keys,
wire messages and native lifecycle behavior remain unchanged. Definitions moved
between modules retain their previous `__module__` paths where existing pickles
or reflection can resolve them through the compatibility aliases.

Cold imports register the historical module for one-to-one native/capture moves,
so `inspect.getfile` and `typing.get_type_hints` resolve before an old facade is
explicitly imported. Capability registries use their existing canonical domain
module names for reflection and new pickles; historical workflow/engine pickle
globals still resolve to the same classes through setup re-exports. This avoids
loading workflow composition merely to import a capability registry.

Repository `scripts` and `install` directories are explicit Python packages for
source operator imports. They are excluded from the Diana wheel; their package
markers prevent third-party top-level `scripts` packages from shadowing local
validation helpers in a fresh non-editable dependency environment.
