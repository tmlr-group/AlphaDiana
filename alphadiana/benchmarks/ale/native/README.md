# Native Mac ALE profile

`macos-python-ahc027-v1` evaluates complete Python contest submissions on Apple
Silicon macOS. Select it explicitly in both the benchmark and scorer. The
existing Docker/GCC path remains the default. This profile is suitable for
comparisons whose baseline and candidate both use this same declared profile;
it does not establish equivalence to Linux/GCC runtime or memory measurements.

The official problem statement, public/private seed inventories, generator,
validity checker, raw scoring function, `Result` aggregation, standings and
performance mapping are unchanged. The profile admits only the exact ALE
revision `f7d927906dc1dcd860ee086e4560d576438b1354` and immutable official ahc027
archive SHA-256
`f557d24377e00d105d6d2a0c5c5413166b6fe87662bdea5b4f163e0b64f21e1b`.
Lite mode uses all **5 public and 200 private seeds**. Full mode retains the
original full inventories. No seed count or scoring criterion is reduced.

## Preparation

Install Diana's `ale-bench` and `native-program` extras into a normal environment.
ALE's CairoSVG dependency requires a native Cairo library. An optional explicit
`library_path` may point to a task-local directory of dylibs; their bytes are
included in profile identity. The worker does not inherit ambient ALE asset,
cache, Python-path, or dynamic-library environment overrides.

Download the unchanged [official ahc027 archive](https://huggingface.co/datasets/SakanaAI/ALE-Bench/blob/main/ahc027.zip)
and keep its name `ahc027.zip`. Install a task-local Rust toolchain. Build the
archive's unmodified official sources and locked Cargo dependencies:

```sh
python -m alphadiana.benchmarks.ale.native.prepare \
  --archive /absolute/assets/ahc027.zip \
  --cargo /absolute/rust-toolchain/bin/cargo \
  --output /absolute/new-tools-directory
```

The preparation command requires a fresh output directory, retains its build
log, and emits the receipt path and digest. It never installs a toolchain or
changes global software. Qualification on this Mac used Rust 1.91.1. The receipt
records compiler versions, original tool-source hashes, and compiled binary
hashes. The admission path verifies receipt and binary bytes before launching
anything. Preparation is an explicit trusted build step, outside scoring.

Use this benchmark configuration (replace paths/digest):

```json
{
  "execution_profile": "macos-python-ahc027-v1",
  "problem_ids": ["ahc027"],
  "code_language": "python",
  "lite_version": true,
  "native": {
    "python": "/absolute/env/bin/python",
    "archive": "/absolute/assets/ahc027.zip",
    "tools_receipt": "/absolute/tools/receipt.json",
    "tools_receipt_sha256": "SHA256_FROM_PREPARATION",
    "library_path": "/absolute/optional-cairo/lib"
  }
}
```

Configure the scorer with the same `execution_profile` and `native` object,
`evaluation_mode: public` for search or `private` for one-shot promotion, and
optionally a positive `session_duration_seconds`. The default whole-session
limit is 300 seconds; declare a larger frozen limit for slower/full inventories.
Only one worker is supported. Unsupported languages/settings are rejected before
asset preparation or candidate execution. Changing profile, official package,
assets, tools, runtime, library bytes or seed inventory invalidates old tasks.

## Execution and ownership

The trusted evaluator owns generated test inputs and invokes the unchanged Rust
checker after each candidate finishes. Each candidate runs in a fresh
`NativePythonRunner` process with deny-default Seatbelt, no network, no fork,
and no host-private reads. It receives only its case input through simulated
standard input and returns standard output. Contest `sys.stdin.buffer` and
`sys.stdout.buffer` are supported. The candidate cannot import evaluator code
with access to test inputs. Public optimization uses Diana's existing
coverage-aware higher-is-better transformation of the official minimization
score; private promotion retains the official standings/performance mapping.

The case deadline is two seconds of wall time after Python startup. RSS includes
the Python interpreter and is monitored reactively against the official 1 GiB
limit. Short-lived peaks can escape reactive sampling. CPU affinity, cgroup hard
quotas and Linux timing are not claimed. Existing native scratch/output/free-host
resource guards also apply. Infrastructure failures raise evaluation errors;
only attributable candidate syntax/runtime/resource failures become failed
cases. A runtime isolation preflight runs even for syntax-invalid submissions.

Trusted worker and Rust tools use Core's exact PID/creation-time ownership
registry; candidate processes use NativePythonRunner's separate registry.
Trusted programs do not detach. The worker is dispatched only after its process
identity is recorded. Core cleanup executes on success, failure and timeout. All worker temporary
inputs live under the private invocation directory; failed cleanup retains that
directory and its exact ownership records for reconciliation.
The trusted worker must not be wrapped in the CLI kernel-label Seatbelt owner:
macOS does not permit the nested candidate sandbox that would require.

## Qualification and attribution

The unchanged official example scores **3302174** with both compiled tester and
visualizer. Opt-in tests run actual invalid output, syntax/runtime failure,
wall deadline, held RSS allocation, private-input denial and registry cleanup:

```sh
DIANA_ALE_NATIVE_CONFIG=/absolute/native-config.json \
DYLD_LIBRARY_PATH=/absolute/optional-cairo/lib \
python -m pytest tests/integration/test_ale_native_macos.py -q
```

The optional environment variable selects test assets; production admission uses
only the explicit config. These tests make no model calls. Resource-failure tests
use separately declared smaller limits and are not scientific ALE results.

Official toolkit: [SakanaAI/ALE-Bench](https://github.com/SakanaAI/ALE-Bench/tree/f7d927906dc1dcd860ee086e4560d576438b1354),
Apache-2.0. Official dataset and original problem assets:
[SakanaAI/ALE-Bench on Hugging Face](https://huggingface.co/datasets/SakanaAI/ALE-Bench),
CC-BY-ND-4.0 as declared by its dataset card; original ahc027 problem by AtCoder.
No problem assets or modified official source are redistributed in Diana.

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [ALE-Bench](../README.md).
