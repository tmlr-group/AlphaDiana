# Candidate-only native Python execution

`alphadiana.harness.native_program` is the public import surface for
`NativeProgramConfig`, `NativePythonRunner`, `NativeRuntimeError`, and
`cleanup_native_processes`. It executes candidate source, not the trusted
verifier. It is separate from the Podman-based native agent harnesses.

## Module map

- `program.py` owns candidate sessions, bounded RPC, runtime identity, resource
  observation, and exact PID/creation-time cleanup.
- `_worker.py` is copied into candidate scratch and is entirely untrusted after
  candidate import. It waits for the controller's durable registration handshake
  before importing any helper or candidate source.
- `_json.py` validates finite, depth-bounded JSON on the trusted RPC side.
- `_linux_sandbox.py` and `_linux_restrict.c` own Linux namespaces and the
  post-exec seccomp boundary. The C source is a required packaged resource.

## Execution contract

The configured Python must be an explicit executable path in an environment
with exactly one `site-packages` directory. The controller requires `psutil`.
The isolated candidate can read its Python runtime, approved `site-packages`,
and scratch; source/editable `.pth` paths are not software grants.

macOS requires `/usr/bin/sandbox-exec` (Seatbelt). Linux requires bubblewrap,
a C compiler, `libseccomp.so.2`, and usable private namespaces. The Linux guard
supports x86-64 and AArch64; unsupported or missing isolation fails closed.
Run `runner.preflight()` to exercise real host-read/write, symlink, network,
fork, parent-signal, and scratch-home checks before evaluation.

Candidate errors and candidate resource breaches remain attributable failures.
Unavailable isolation, host safety floors, invalid RPC, and a total deadline
that expires while the verifier leaves the candidate idle are infrastructure
errors, not candidate zeros. Verifier code and private gold never belong in
candidate source or helper sources.

RSS, scratch byte/entry, and host-free-resource guards are reactive observation,
not cgroup or filesystem hard quotas. Thread environment variables are library
requests, not a hard CPU-core allocation. Runtime identity reports these limits
and hashes the interpreter, worker, controller, and JSON parser; Linux identity
also binds the launcher, guard, bubblewrap, kernel, and machine. Diana's new
schema namespace does not identify earlier Hebe records as equivalent.

An instance binds this admission record once. It owns the worker bytes used by
every session and the guard built from a private copy of the admitted C source.
Reading `identity` returns an independent record without rescanning software.
EvoX preflights each runner at setup; every candidate session still establishes
the sandbox and completes the worker bootstrap before candidate import. Install
or runtime updates require a new runner rather than an identity lookup.

An execution owner that can outlive its controller should provide an absolute
private `control_root`, and call `cleanup_native_processes(control_root)` after
outer timeout/failure. Cleanup validates ownership, mode, schema, PID, and
creation time before signaling exact registered process instances, including
detached processes; it must not be replaced with process-group cleanup alone.

Call `runner.close()` at normal owner teardown. It closes only the runner's
active sessions, removes its default temporary process registry, and releases
its Linux guard. An explicitly supplied registry directory and other runners'
records remain untouched. Close is idempotent; a closed runner cannot start a
new candidate session.

## Local verification

Run `python -m pytest tests/unit/harness/environments/test_native_program.py` on macOS with a
science-capable Python environment. Linux kernel checks are opt-in:

```sh
ALPHADIANA_LINUX_INTEGRATION=1 python -m pytest \
  tests/unit/harness/environments/test_native_program.py tests/unit/harness/environments/test_linux_sandbox.py
```

The Linux Node thread/process canary uses `node` on `PATH`, or
`ALPHADIANA_TEST_NODE`. `ALPHADIANA_TEST_CONDA_PYTHON` optionally adds an
explicit Conda-layout check. All canaries are constructed and use no model
account, private dataset, or GPU.

## Candidate and verifier boundary

- Execute candidate-only programs through the declared protocol. Keep trusted scoring inputs in the separate evaluator owner.
- Transport retained evidence rather than reading arbitrary subject-created files as authoritative scores.
- Preserve worker ownership, termination, and the existing platform restrictions when changing the execution path.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
