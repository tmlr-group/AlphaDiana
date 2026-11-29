# Native Mac ALE profile

`macos-python-ahc027-v1` evaluates complete Python contest submissions for ALE
problem `ahc027` on Apple Silicon macOS. Select it explicitly in both the
benchmark and the scorer; the Docker/GCC path remains the default.

Use it only for comparisons whose baseline and candidate both use this same
declared profile. It does not establish equivalence to Linux/GCC runtime or
memory measurements.

## What stays official

- Unchanged: the official problem statement, public/private seed inventories,
  generator, validity checker, raw scoring function, `Result` aggregation,
  standings and performance mapping.
- Admitted inputs: only ALE revision `f7d927906dc1dcd860ee086e4560d576438b1354`
  and the immutable official ahc027 archive with SHA-256
  `f557d24377e00d105d6d2a0c5c5413166b6fe87662bdea5b4f163e0b64f21e1b`.
- Seeds: lite mode uses all **5 public and 200 private seeds**; full mode keeps
  the original full inventories. No seed count or scoring criterion is reduced.

## Preparation

1. Install Diana's `ale-bench` and `native-program` extras into a normal
   environment. ALE's CairoSVG dependency needs a native Cairo library.
2. Download the unchanged
   [official ahc027 archive](https://huggingface.co/datasets/SakanaAI/ALE-Bench/blob/main/ahc027.zip)
   and keep its name `ahc027.zip`.
3. Install a task-local Rust toolchain (qualified with Rust 1.91.1).
4. Build the archive's unmodified official sources and locked Cargo dependencies
   into a fresh output directory:

   ```sh
   python -m alphadiana.benchmarks.ale.native.prepare \
     --archive /absolute/assets/ahc027.zip \
     --cargo /absolute/rust-toolchain/bin/cargo \
     --output /absolute/new-tools-directory
   ```

The preparation command is an explicit trusted build step, outside scoring:

- It requires a fresh output directory, keeps its build log, and prints the
  receipt path and digest.
- It never installs a toolchain or changes global software.
- The receipt records compiler versions, original tool-source hashes, and
  compiled binary hashes. Admission verifies receipt and binary bytes before
  launching anything.

## Configuration

Benchmark configuration (replace paths and digest):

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

Scorer configuration:

| Key | Value |
| --- | --- |
| `execution_profile`, `native` | The same values as the benchmark. |
| `evaluation_mode` | `public` for search, `private` for one-shot promotion. |
| `session_duration_seconds` | Optional positive whole-session limit; default 300. Declare a larger frozen limit for slower or full inventories. |

- `native.library_path` is optional: a task-local directory of dylibs whose bytes
  are included in profile identity. The worker does not inherit ambient ALE
  asset, cache, Python-path, or dynamic-library environment overrides.
- Only one worker is supported. Unsupported languages or settings are rejected
  before asset preparation or candidate execution.

### Profile identity

The profile identity covers the official package, assets, tools, runtime,
library bytes, seed inventory, and Diana's evaluator source bytes. Changing any
of them invalidates previously admitted tasks. After updating Diana (including an
import or worker-path change), re-admit tasks; source-drift checks reject tasks
frozen under the previous source.

## Execution and ownership

### Candidate isolation

- The trusted worker runs as `alphadiana.benchmarks.ale.native.worker`. The
  trusted evaluator owns generated test inputs and invokes the unchanged Rust
  checker after each candidate finishes.
- Each candidate runs in a fresh `NativePythonRunner` process with
  deny-default Seatbelt, no network, no fork, and no host-private reads.
- A candidate receives only its case input through simulated standard input and
  returns standard output. Contest `sys.stdin.buffer` and `sys.stdout.buffer`
  are supported. It cannot import evaluator code with access to test inputs.
- Public optimization uses Diana's coverage-aware higher-is-better
  transformation of the official minimization score; private promotion keeps the
  official standings/performance mapping.

### Limits and failures

- Case deadline: two seconds of wall time after Python startup.
- Memory: RSS, including the Python interpreter, is monitored reactively against
  the official 1 GiB limit; short-lived peaks can escape sampling.
- Not claimed: CPU affinity, cgroup hard quotas and Linux timing. Existing native
  scratch/output/free-host resource guards also apply.
- Infrastructure failures raise evaluation errors. Only attributable candidate
  syntax/runtime/resource failures become failed cases. A runtime isolation
  preflight runs even for syntax-invalid submissions.

### Process ownership

- The trusted worker and Rust tools use Core's exact PID/creation-time ownership
  registry; candidate processes use `NativePythonRunner`'s separate registry.
- Trusted programs do not detach. The worker is dispatched only after its
  process identity is recorded.
- Core cleanup runs on success, failure and timeout. All worker temporary inputs
  live under the private invocation directory; failed cleanup keeps that
  directory and its exact ownership records for reconciliation.
- Do not wrap the trusted worker in the CLI kernel-label Seatbelt owner: macOS
  does not permit the nested candidate sandbox that would require.

## Qualification

The unchanged official example scores **3302174** with both compiled tester and
visualizer. Opt-in tests cover actual invalid output, syntax/runtime failure,
wall deadline, held RSS allocation, private-input denial and registry cleanup:

```sh
DIANA_ALE_NATIVE_CONFIG=/absolute/native-config.json \
DYLD_LIBRARY_PATH=/absolute/optional-cairo/lib \
python -m pytest tests/integration/test_ale_native_macos.py -q
```

`DIANA_ALE_NATIVE_CONFIG` only selects test assets; production admission uses
only the explicit config. These tests make no model calls. Resource-failure
tests use separately declared smaller limits and are not scientific ALE results.

## Attribution

- Official toolkit:
  [SakanaAI/ALE-Bench](https://github.com/SakanaAI/ALE-Bench/tree/f7d927906dc1dcd860ee086e4560d576438b1354),
  Apache-2.0.
- Official dataset and original problem assets:
  [SakanaAI/ALE-Bench on Hugging Face](https://huggingface.co/datasets/SakanaAI/ALE-Bench),
  CC-BY-ND-4.0 as declared by its dataset card; original ahc027 problem by
  AtCoder.
- No problem assets or modified official source are redistributed in Diana.

## Verification

Use [tests for this capability](../../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [ALE-Bench](../README.md).
