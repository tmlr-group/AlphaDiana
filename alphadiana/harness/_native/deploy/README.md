# Native bridge runtime

The build definition and dependency locks package the Python bridge and Node
Pi runtime. The progress helper emits run progress for the caller.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bridge.py`](bridge.py) | Solver driver for disposable containers or explicit trusted host processes. |
| [`Containerfile`](Containerfile) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`package-lock.json`](package-lock.json) | Locked Node dependency graph for reproducible installation. |
| [`package.json`](package.json) | JSON resource with `private`, `dependencies` fields. |
| [`pi_progress.py`](pi_progress.py) | Bounded, non-authoritative Pi observations; canonical stdout stays intact. |
| [`pi_runtime.mjs`](pi_runtime.mjs) | Node bridge to the pinned Pi runtime; called by the native adapter. |
| [`requirements.in`](requirements.in) | Direct Python dependency inputs used to generate the pinned bridge requirements. |
| [`requirements.txt`](requirements.txt) | Text resource: requirements. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Shared native harness internals](../README.md).
