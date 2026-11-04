# Committed result and derived-view failure boundary

This is an S2/S6 behavioral repair before workflow relocation. It does not change benchmark criteria, score validity, result schemas or the existing approved offline combination.

The frozen `f55dc9c2` baseline reproduced a storage-authority defect: after a valid JSONL row was written and closed, failure of the derived per-task JSON view was treated as a subject failure. With one retry configured, the runner invoked the subject twice and retained `valid_scored`, `runtime_error`, `valid_scored` rows for the same sample. The baseline receipt records two separate subject side effects; no model or remote service was involved.

The canonical append-only JSONL row is authoritative after its write and close succeed. A later per-task view failure now raises `ResultViewWriteError`, retaining the result path, task and sample identity, with the original write error as its cause. This classification applies to both scored results and already-failed subject results. Errors before JSONL completion retain their previous classification; a successful close is not a claim of power-loss durability or an atomic transaction across artifacts.

The runner does not replace a committed result with another error row and does not retry the subject to repair a view. Both existing retry policies refuse this operation failure. In-flight work and owned dispatch resources drain before the runner surfaces the failure. The service can therefore report an operation failure while result readers still see the original authoritative outcome. A fresh runner resumes a valid completed sample without another subject call. A committed subject failure remains a failed sample, eligible for the existing explicit resume policy; it is not promoted to a valid result.

The derived per-task JSON may remain absent or incomplete after this error. This change does not claim it has been reconstructed. Consumers needing a repair must use the authoritative JSONL and must not repeat the subject merely to populate a view. The separate S6 decisions for interrupted pre-commit attempts, unknown external side effects, service-directory ownership and durable request admission remain open.

## Measured validation

Seven focused regression cases passed on Python 3.13, followed by **42 affected cases passed, 0 failed or skipped**. A real filesystem conflict covers valid and failed subject outcomes under both retry policies. Pre-commit archive failures are not mislabeled as committed. An Event-controlled concurrent witness proves that another actual subject call drains before the operation failure is surfaced. The valid-result case also verifies fresh resume has zero additional calls and preserves the exact JSONL bytes.

The broader affected selection includes run ownership, optional-metric persistence, existing pool lifecycle, observational metrics, rescoring validity and analysis evidence paths. Ruff passed for both changed runtime files and the new test file. Independent review read the complete append/error, retry and cleanup paths without rerunning tests. The exact retained receipts and source hashes are indexed in [the validation record](issue-139-result-authority-validation.json).

These are focused source checks in the fresh minimal development environment with the exact Core lease wheel. The separately frozen `9d3bf157` installed matrix covers the previous ownership candidate; it does not validate this later repair. A new installed combination and the remaining S1–S10 gates are still required.
