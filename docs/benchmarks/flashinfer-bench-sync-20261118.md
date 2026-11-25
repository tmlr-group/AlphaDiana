# FlashInfer branch synchronization — 2026-11-18

This record covers feature-branch publication, not approval to merge or a new
GPU benchmark result. Runtime lifecycle and scoring integration require review.

## Candidates and preservation

- Diana FlashInfer candidate: `7b3eadd0` on `feat/flashinfer-bench-148`.
- Pi integration candidate: `07be321ef74ea533da1a1931645be293f719c25c`.
  Its runtime and tests are identical to the FlashInfer candidate; only its
  historical integration document differs.
- Both include main `b92cd1ee8eaef81e7364de49445eb5089752ee03` and remote
  FlashInfer head `d345e28556d0f210ae6a87b2a4169557df704721`.
- The only conflict was `.gitignore`: retain both FlashInfer and GEARS config
  exceptions. Main's Pi harness, GEARS and biology code remain byte-identical
  to main. Remote supported-set inventory and reporting changes are retained.
- `f23a2a0b` adds the instance-scoped CUDA allocator adapter and six regression
  tests; `fb1a490a` documents its scope. No evaluator tolerances or test inputs
  change. Existing experiment snapshots were not redeployed.

## Verification

macOS, Python 3.13.5, pytest 9.0.3, installed Pi 1.5.0 and Node 22.22.0.
Core source `16435f677648fb8239fe5eb8738fde25d385a419` and its CLI are on
PYTHONPATH with the candidate checkout. Pytest plugin autoload is disabled.
The first command below ran on the integration candidate; the provider's
runtime and test tree are identical.

```sh
python -m pytest -q -ra \
 tests/unit/benchmarks/test_flashinfer_bench.py \
 tests/unit/benchmarks/test_flashinfer_memory.py \
 tests/unit/harness/test_direct_llm_provider_parameters.py \
 tests/unit/harness/test_pi_context_window.py \
 tests/unit/harness/test_pi_runtime_settings.py \
 tests/unit/harness/test_pi_mcp_tool_session.py \
 tests/unit/measurement tests/integration/test_layer_boundaries.py \
 tests/integration/test_main_review_regressions.py tests/contracts
```

Result: **359 passed, 19 skipped, 1 failed**. The failure is
`test_real_mcp_result_receipt_replay_and_owned_cleanup`: after closing its local
HTTP endpoint, the test expects URLError but receives TimeoutError. The exact
same node fails on an isolated main checkout in the same environment (1 failed,
2.60 seconds); both the test and Pi tool-session source match main. This is a
recorded baseline failure, not a passing suite or a fixed MCP defect.

```sh
python -m pytest -q -ra \
 tests/unit/harness/test_pi_context_window.py \
 tests/unit/harness/test_pi_runtime_settings.py \
 tests/unit/data_preprocess tests/unit/results \
 tests/unit/benchmarks/test_prepared.py
```

Result: **666 passed, 9 skipped**, with ALPHADIANA_PI_BIN,
ALPHAHEBE_TEST_NODE and ALPHAHEBE_TEST_PI_SDK pointing to the installed Pi 1.5
and Node. Remaining skips require optional datasets, scientific packages or
external checkouts. The earlier command additionally skipped opt-in container,
serving and Pi fixtures; native Pi fixtures were enabled in this second command.

The allocator regression alone passes all six tests. Ruff check/format on the
allocator and FlashInfer benchmark modules passes; additional checks cover the
FlashInfer inventory, analysis, workflow and lazy prepared-data exports.
`git diff --check` passes. No GPU, clean-wheel-install, Python 3.10 or full-repo
qualification is claimed. Historical GPU cache evidence validates the mechanism,
not this exact newly integrated subclass. No shared services were changed.

## Raw evidence

Logs are retained outside Git; SHA-256 identifies each captured log:

- `sync-diana-20261118.log`: `efda340f020a236dfc0851fd04dac1a24649e246dea6f7b940879b47fe0430eb`
- `sync-diana-baseline-20261118.log`: `8a1da537d6cb645fb49527aa48940db66a762ae38d37d3dadb63fd0d09a84676`
- `sync-diana-consumers-20261118.log`: `02bfaa5f2acdfa3afd7dfd24a7c32a13df0b6dc46781d19ef8ac7bed1c34584e`
