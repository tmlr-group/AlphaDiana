# FlashInfer PR validation, 2026-11-16

Refs [#148](https://github.com/tmlr-group/AlphaDiana/issues/148).
The branch was synchronized with main without changing the experiment settings.
The three concurrent insertions in benchmark registration, scorer registration,
and optional dependencies retain both branches' additions.

## Tested identities

- Diana candidate: `6e285251faa9a449e5402af65b4a241056474b0a`.
- Integrated main: `77a3c1b476901aa557b89d3385452fba75541791`.
- Core and CLI source: `16435f677648fb8239fe5eb8738fde25d385a419`.
- Linux CPU environment: Python 3.10.12; Diana 0.2.3, Core 0.1.4, CLI 0.2.1,
  pytest 8.3.3, Pydantic 2.9.2, OpenAI SDK 1.70.0, datasets 5.2.0,
  PyArrow 25.0.1, setuptools 84.2.1, wheel 0.48.0.

All three first-party packages were built from the recorded source and installed
as non-editable wheels in a fresh environment. This is an explicit compatibility
combination, **not approved release-artifact qualification**. Main's dependency
requires Core >=0.1.4, but its committed approved artifact manifest still selects
Core 0.1.1. Neither the dependency requirement nor that manifest was changed here.

## CPU checks

For source tests, run from the candidate checkout:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
python -m pytest -q -p no:cacheprovider --tb=short \
  tests/unit/benchmarks/test_flashinfer_bench.py \
  tests/unit/harness/test_direct_llm_provider_parameters.py \
  tests/contracts tests/integration/test_layer_boundaries.py \
  tests/unit/data_preprocess/test_prepared_datasets.py \
  --junitxml=source.xml
```

Result: **123 passed**. This covers the FlashInfer manifest/scoring/reporting
boundaries, actual public Runner and resume behavior with model/evaluator doubles,
prepared-data compatibility, canonical owners, and repository layer contracts.
The first run had 121 passes and two missing-CLI dependency errors. Installing
the recorded CLI wheel resolved both; the earlier logs remain preserved.

For installed checks, copy the FlashInfer and Direct-provider test files into an
external `installed-tests` directory. Run outside the source tree with
`PYTHONPATH` unset and the same environment variables:

```sh
python -m pytest -q -p no:cacheprovider --tb=short installed-tests \
  -k 'not example_recipe' --junitxml=installed.xml
python -m pip check
```

Result: **49 passed, 1 deselected**; `pip check` reports no broken requirements.
The deselected source-tree example test passed in the source suite. Additional
cold checks confirmed that both Core and Diana import from the new environment's
site-packages, distributions are non-editable, capture aliases keep their
canonical owner, and native `bridge.py` / `pi_runtime.mjs` resources are packaged.

Windows Python 3.11.9 with the existing Core 0.1.1 environment separately passed
47 FlashInfer tests (two POSIX Runner cases deselected). The expanded Windows
contracts run had 32 passes and six failures related to POSIX locks, path
separators, and locale decoding. The same six node IDs failed on main in that
same environment; they all pass in the Linux checks above.

Ruff 0.17.4 passes on all new Python files and the changed prepared-data export
module. The two existing registration files retain main's 19 and 55 findings,
respectively; a same-configuration comparison found no additional code/message
findings. Whitespace checks pass. No full-repository lint pass is claimed.

## Evidence and limits

Raw JUnit XML, logs, package inventory, validation script and initial dependency
failure are retained in `cpu-validation-evidence.zip`, under the task directory
`/data/tian/diana-flashinfer-148-20261116-pr` on gpu-host-1. Archive SHA256:
`d9cbe37e22e321c0bb0a2759e44079ecbf2b6af54390565701f67d346a7b121a`.

| Wheel | SHA256 |
| --- | --- |
| `alphadiana-0.2.3-py3-none-any.whl` | `ef291f0389325b25b4e9ac12ec554b5ec28e9e5c54de767e420e4c48c5065c62` |
| `alphacore-0.1.4-py3-none-any.whl` | `386ef8e25800fcdf19a64c7b471dc43282ced99ac741bd655e6b68f03f6002d8` |
| `alphacore_cli-0.2.1-py3-none-any.whl` | `c458035f9d725f2bbb0af3558bdbe1a2f435731a5978c4cfea6c0dde6b829d25` |

This preflight used CPU only, with CUDA visibility empty. No model generation,
native Pi episode, GPU scoring, Mac qualification, Python 3.13 matrix, or approved
installer-artifact gate ran for this candidate. The dated
[A100 report and problem ledger](flashinfer-bench-a100-20261113.md) remain bound
to their original source and wheel identities. In particular, ten-task pipeline
completion does not establish a generally stable source-generation setting, and
full supported-set acceptance remains unfinished. #148 must remain open.

Later changes in this PR that only add this report or clarify dates do not alter
the tested runtime tree. Post-merge validation applies to the actual future merge
SHA and has not been performed by this PR-only handoff.

## Review-fix validation

Follow-up to PR head `8c01b445d6b8b0f395b4b09ff6539adcd22bfe28`:
offline reporting now reconciles raw official traces and the packaged candidate
with persisted scores, rather than checking only the trace count. The public
example accepts `--reuse-smoke` to seed a full run from the unchanged initial ten
records. Source identity and generation settings must match; scored failures are
retained, and only the remaining definitions are generated.

Validation used macOS, Python 3.13.5, pytest 9.2.0 and Core/CLI source
`16435f677648fb8239fe5eb8738fde25d385a419`. This is a separate source compatibility
check, not the earlier Linux wheel environment or approved release qualification.
Set `CORE_SOURCE` to that checkout and run from the Diana candidate:

```sh
PYTHONPATH="$CORE_SOURCE/src:$CORE_SOURCE/apps/cli/src:$PWD" \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 CUDA_VISIBLE_DEVICES='' \
python -m pytest -q -p no:cacheprovider --tb=short \
  tests/unit/benchmarks/test_flashinfer_bench.py \
  tests/unit/harness/test_direct_llm_provider_parameters.py \
  tests/unit/data_preprocess/test_prepared_datasets.py \
  tests/contracts tests/integration/test_layer_boundaries.py
```

Result: **137 passed, 2 skipped**. Regression coverage includes changed trace
status, candidate identity, workload, speedup and result score; changed generation
settings and manifest; incomplete/duplicate/unscored smoke records; and the real
public Runner with CPU model/evaluator doubles. A twelve-definition fixture makes
ten initial calls and only two additional calls, preserves the initial zero, and
adds no calls on resume. Modifying the original JSONL invalidates full replay.
No model service, GPU evaluation, new benchmark score or full-set acceptance is
claimed. The historical experiment results above remain unchanged.

A follow-up to `2628ccc3` restores the standard per-task JSON views for imported
records. The same suite now reports **139 passed, 2 skipped**. New regressions
inject a view-write failure after the canonical import, recover without changing
the JSONL or making new model calls, retain the latest failed sample when rebuilding
views, and reject malformed canonical rows before writing any repaired views.

## Concurrent generation with serial scoring

Follow-up to `7fea84a2`: the 128k non-thinking profile now uses ten in-flight task
slots. FlashInfer's shared scorer serializes validation, official evaluation and
cleanup; queue wait is recorded independently of evaluation time. The profile
retains null HTTP/stream deadlines, one sample per definition and zero retries.

Using the same CPU source environment, run the review-fix command above plus
`tests/unit/api/test_result_paths.py` and
`tests/unit/workflows/test_committed_result_failure.py`.
Result: **170 passed, 2 skipped**. New tests use the actual public recipe, Direct
agent and Runner with model/evaluator boundary doubles. Ten requests meet at a
barrier (observed generation peak 10), while evaluator peak stays 1. Both normal
completion and an injected evaluator failure finish all ten attempts without
resampling; the failed evaluation remains unscored. Completed runs resume without
new model requests. Modified Python files pass Ruff; whitespace checks pass.

These are scheduling and persistence checks, not a live vLLM load test or GPU
timing qualification. The documented historical GPU evidence is unchanged.
