# Native bridge runtime

The build definition and dependency locks package the Python bridge and Node
Pi runtime. The progress helper emits run progress for the caller.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bridge.py`](bridge.py) | Solver driver for disposable containers or explicit trusted host processes. |
| [`Containerfile`](Containerfile) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`package-lock.json`](package-lock.json) | Locked Node dependency graph for reproducible installation. |
| [`package.json`](package.json) | Pins the Pi coding-agent dependency used by `pi_runtime.mjs` and the native image build. |
| [`pi_progress.py`](pi_progress.py) | Bounded, non-authoritative Pi observations; canonical stdout stays intact. |
| [`pi_runtime.mjs`](pi_runtime.mjs) | Node bridge to the pinned Pi runtime; called by the native adapter. |
| [`pi_bundle.py`](pi_bundle.py) | Validate harness manifests and load isolated candidate-local Pi implementation overrides. |
| [`requirements.in`](requirements.in) | Direct Python dependency inputs used to generate the pinned bridge requirements. |
| [`requirements.txt`](requirements.txt) | Hash-pinned Python dependencies installed by the native bridge image build. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Shared native harness internals](../README.md).
