# Workflow inspection: PR validation

This is a partial implementation of [Diana #152](https://github.com/tmlr-group/AlphaDiana/issues/152), within #151. It carries forward #131/#133 after the Core GUI ownership move.

Diana owns retained evidence, artifact binding, workflow resource/outcome measurements, and service operations. Core GUI owns HTTP, interactive presentation, selection and layout. Both candidates must be used together for the full inspector; no harness or integration implementation was changed.

## CPU validation (2026-11-10)

Source bases: Diana 40bcee3f6aaeaaad42446616b51aab5de5a3c791 and Core fec20a00578b830850b399fd4d66b6e24e13a709. All author checks ran on A100 CPU with CUDA_VISIBLE_DEVICES empty.

| Check | Observed result |
| --- | --- |
| python -m pytest -q -p no:cacheprovider tests/unit/analysis tests/unit/workflows tests/unit/api tests/unit/evaluation_service tests/contracts/test_repository_layout.py tests/contracts/test_structure_owners.py | 507 passed |
| Core GUI evaluation, lifecycle and workflow HTTP tests | 15 passed, both source and non-editable wheel installation |
| node --test tests/*.test.mjs (Core evaluation frontend) | 40 passed |
| npm run build; npm run lint (Core evaluation frontend) | Passed |
| setuptools.build_meta.build_wheel for Diana, Core foundation and GUI | Passed using cached build dependencies |
| Install three wheels with --no-index --no-deps --force-reinstall in an isolated validation environment | Passed; runtime origins are site-packages, no source PYTHONPATH |
| Browser over installed wheels, saved multi-agent AIME, ordinary AIME and Terminal | Passed, including linked selection, aggregation, tool details and 450px viewport |
| Harness/integration comparison against Diana base | 537 harness files and 6 integration files unchanged |

The HTTP regressions belong to Core rather than importing transport into Diana tests. Existing CPU tests and real retained results remain different forms of evidence. The three-wheel setup reuses existing third-party dependencies; it is not a new clean-network dependency qualification.

## Real retained evidence and limits

The multi-agent example contains coordinator/solver-a/solver-b, four provider requests, 9318 input and 4310 output tokens, original solve time 161.744 seconds and correct AIME answer 62. Two child native intervals overlap; HTTP and native clocks remain separate. Child agents reached their configured step limit, so the final correct answer is not evidence that each child completed an independent solution.

Ordinary OpenCode AIME retains 60292/4915 input/output tokens; Terminal OpenClaw retains 191544/1738. Reopening these saved workflows required no model request. Some per-event usage and time alignment remain Unknown. Repeated operations can be summarized without changing the original graph or measurements.

No GPU/model/container experiment was launched for PR preparation. Real Bio inspection requirements, live OTLP ingestion/index recovery, search, large/multimodal payloads, full critical paths, the remaining robotics evidence and a second matched multi-agent task are not established here. This delivery does not close #152 or #151.

Full saved-run acceptance history is in workflow-acceptance.md and adapter/resource semantics in workflow-observability.md. Earlier overhead/comparison results remain bound to their original snapshots and populations, not recast as a new experiment on this PR.

## 2026-11-13 synchronization and continuous scoring

Synchronized Diana main 5ab31ac6347898c60ad98290fc83910c0d0d7aca and Core main
7d96ada7b8e71a1cf54040874c757cc3317071c8 into the PR branches, without merging
either PR. Both timeout protections (invalid request audit and continuous score
contract) and runner observation/scorer/agent identity initialization are retained.

A constructed continuous result reproduced a compatibility defect: a measured
score of 0.4 with no binary correctness was reported as accuracy 0 and zero correct
results per second. Workflow reports now use the canonical score contract, expose
score_kind, leave binary success/rate/cost-per-correct fields null for continuous
runs and retain their real resource totals. Valid continuous attempts have a
separate scored outcome rather than appearing unscored. This is deterministic
contract validation, not real Bio acceptance.

The updated 19-entry registry inventory explicitly lists direct_bio with native
inspection acceptance pending. No harness, integration or scorer implementation
was changed relative to these synchronized main baselines.

A100 CPU checks passed: 563 Diana tests (including results/continuous-score suites),
27 targeted Core GUI API/lifecycle tests, 64 full GUI tests over non-editable
wheels, 40 frontend tests, build/lint and the retained AIME/Terminal browser checks.
The original graph/usage and missing dependency/time evidence remain unchanged.
All outputs stay on the server; no new provider or GPU work was performed.
