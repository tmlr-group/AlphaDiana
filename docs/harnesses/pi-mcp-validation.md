# Pi/MCP tool-session validation

This is the tool-use slice of [Diana #135](https://github.com/tmlr-group/AlphaDiana/issues/135).
It is independent of the pending benchmark/baseline integration. No Core or
Apollo source changes are required by this PR. Scientific computation and
artifact authority remain in Apollo.

## Tested artifacts

- Diana target main: `40bcee3f6aaeaaad42446616b51aab5de5a3c791`.
- Candidate wheel: `alphadiana-0.2.0-py3-none-any.whl`, SHA256
  `ef8acc46a5b65283ff65e68935ef06af8bd7c5f6e7da241b100573f861c39e55`.
- Core foundation/CLI: installed wheels built from main
  `fec20a00578b830850b399fd4d66b6e24e13a709` (`0.1.1` / `0.2.0`).
- Apollo: installed `4.0.0.dev0` provider from the existing precheck combination
  at `4aad8dee0414178fcdb0522b3c887fc1dea85063`; its real Bio MCP stdio entrypoint
  served a constructed public JSON artifact. Scientific predictors/validators
  in that fixture fail immediately if called.
- Native image built from the unchanged Node digest, Pi 0.85.1 npm lock and
  Python requirements in `harness/_native/deploy/Containerfile`:
  `sha256:e143ff37c2fc3b5f11c7625fa950dc8225372f5a041beece5a059caf27f27cb2`.
  Its bridge SHA256 matched the candidate source:
  `2bd8ff070e8bbf9a5cbab68a874a4fde8f5f5a0c73a5771492e06d3882184e5c`.
- Linux process qualification image:
  `sha256:a65c62b05379c35355da1a38bd2f2500cc75e9145bff12a98a8abd441aea395e`.
  This local derivative adds the same Diana/Core wheels and Linux test/MCP
  dependencies; it does not change the production image recipe or pins.

Host runtimes were CPython 3.10.19 and 3.13.13 with Node 24.12.0. Containers used
CPython 3.11.2, Node 24.14.0 and Pi 0.85.1 (AMD64 under an ARM64 rootless Podman
VM). MCP 1.30.0 and jsonschema 4.26.0 were tested. The Pi tarball and dependencies
retained their lock integrity checks when an alternate download CDN was needed.

## Results

### Target Linux VM

Primary acceptance ran in an existing Debian 13 ARM64 virtual machine, Linux
6.12.57, CPython 3.13.5, Node 24.12.0 and real Pi 0.85.1. It used the same Diana
wheel and Core artifacts listed above, with an isolated environment and the
installed Apollo wheel built from the listed provider commit.

| Command / profile | Observed result |
| --- | --- |
| `ALPHADIANA_LINUX_INTEGRATION=1 ALPHADIANA_PI_BIN=... python -m pytest -q tests/contracts tests/unit/harness tests/integration/test_native_baseline_adapters.py tests/integration/test_native_review_regressions.py tests/integration/test_pi_mcp_tools.py` | **804 passed, 27 skipped, zero failures; 72.20 s** |
| Installed-wheel `python -m pytest -q tests/unit/harness/test_pi_mcp_tool_session.py tests/integration/test_pi_mcp_tools.py`, with real Pi and installed Apollo | **27 passed, 5 skipped; 20.30 s** |
| Initial focused real-Pi host/process transport checks | 6 passed, 6 deselected; 9.03 s |

The Linux integration switch enabled the real bubblewrap/seccomp Python and
Node isolation checks, including scientific imports and private-authority
canaries. The broad profile also exercised the installed Pi's existing bounded
shell/turn behavior. Remaining skips are optional image/provider profiles, the
macOS-only capability check and an absent optional collection dependency; they
are not test failures. In the installed MCP profile, the five skips require a
locally supplied Pi Podman image; those paths have separate evidence below.

Prerequisites were bubblewrap, GCC/libc headers and the test's SciPy dependency.
`TMPDIR` pointed to an owned directory on the guest disk: the VM's default
984 MiB `/tmp` tmpfs was below the unchanged 1 GiB host scratch safety floor.
No isolation or resource thresholds were lowered.

The guest also exposed an existing brittle shell-test assertion: GNU coreutils
9.7 reports `timeout:`, rather than `/usr/bin/timeout:`. The original assertion
failed on clean target main as well. This PR accepts the program basename while
retaining checks for TERM, exit 124, preserved output, bounded elapsed time and
absence of surviving child output. Runtime behavior is unchanged.

### Additional host and container profiles

All commands used `PYTHONDONTWRITEBYTECODE=1`,
`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` and `-p no:cacheprovider`. macOS source tests
used an owned canonical temporary directory rather than the `/var` symlink.

| Command / profile | Observed result |
| --- | --- |
| `python -m pytest -q tests/unit/harness/test_pi_mcp_tool_session.py tests/integration/test_pi_mcp_tools.py` from outside the checkout, non-editable wheel, CPython 3.10 | 28 passed, 4 Linux-only cases skipped; 53.40 s |
| Same installed-wheel command, CPython 3.13 | 28 passed, 4 Linux-only cases skipped; 53.84 s |
| `python -m pytest -q tests/integration/test_pi_mcp_tools.py -k linux_process` in the Linux qualification image, same installed wheel | 4 passed, 8 deselected; 49.82 s |
| Installed provenance, packaged `assets/mcp_tools.ts`, lazy MCP/jsonschema/Apollo import checks; `uv pip check` | Passed on both host Python versions |
| `python -m pytest -q tests/contracts tests/unit/harness tests/integration/test_native_baseline_adapters.py tests/integration/test_native_review_regressions.py`, CPython 3.10 | 763 passed, 55 skipped, 1 base-reproduced macOS shell assertion failure |
| Same broad source command, CPython 3.13 | 729 passed, 55 skipped, 35 base-reproduced macOS failures |
| Ruff on changed Python files; `git diff --check` | Passed |
| `ruff check alphadiana tests install scripts` compared with clean main | 137 existing diagnostics on each tree; no new diagnostics |

The 28 installed-wheel passes include 20 session/authorization/lifecycle tests
and eight real-Pi end-to-end cases per Python version. The additional four Linux
cases exercise the complete `PiAgent(runtime="process")` owner. No source or
sibling-provider `PYTHONPATH` was injected into Diana's installed environment.
The Apollo child alone receives the isolated constructed factory module path.

Covered behavior includes exact task grants and catalog forwarding, ordinary
tool errors, schema/argument validation, credential redaction, replay identity,
call/result limits, sealed-file drift, registration acknowledgement, shutdown
during an in-flight request, idle provider disappearance, timeout/crash failure
and owned MCP process/container cleanup. A real Pi run found and fixed the
extension lifecycle error: active tools must be set on `session_start`, after
Pi has initialized extension action methods.

## Earlier macOS diagnostics

The failing node IDs were compared with the same tests on a clean checkout of
the exact target main in the same environments. They match exactly:

- Both versions: the original shell test expected an absolute program-name
  prefix and GNU TERM spelling. Linux qualification above subsequently found
  and corrected the brittle absolute-prefix requirement; the macOS command
  also emits different signal text.
- CPython 3.13: 34 native-program tests fail when the restricted worker attempts
  to spawn the Homebrew Python.app interpreter (`posix_spawn: ... Undefined
  error: 0`). These native-program files are unchanged by this PR. Clean-main
  comparison: 35 failed, 28 passed, 1 skipped for native-program plus shell tests.
- CPython 3.10 clean-main shell comparison: 1 failed, 9 passed, 1 skipped.

These earlier macOS broad profiles are not claimed fully green; Linux is the
target and its enabled profile passes above. The test repair checks the same
shell behavior without requiring a version-specific diagnostic prefix.
Scorers, capability gates and runtime pins are unchanged.
Diana has shared skill forwarding and an existing validation guide but no
`DEVELOPMENT.md`; this PR does not adopt another repository's governance policy.

## Acceptance boundary

The same installed Apollo MCP service works through direct calls, host Pi and
Podman Pi. The Linux process profile is also exercised with the real Pi and MCP
runtime. Tools, input schemas, arguments, complete results, actual-call counts,
partial/final receipts and cleanup are checked. Every model response is from a
deterministic local fixture, with networking disabled for the Linux process
qualification container except its loopback interface.

No paid model calls, GPU runs, real STATE inference, TEST evaluation, KG study,
benchmark/baseline integration or scientific readiness certification occurred.
The RFC remains open. Delivery is a PR only; merge and post-merge qualification
are not part of this change.
