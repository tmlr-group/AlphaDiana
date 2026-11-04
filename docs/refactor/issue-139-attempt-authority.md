# Issue 139: uncertain attempts and tracked redo

This S2/S6 repair adds required subject admission to the existing Runner and result store. It does not move their owners or complete the full refactor. A released run lease proves that its owner exited; it cannot prove that an unrecorded subject had no effect.

## Measured baseline

At Diana `8b7857f6a0ade40f821c502dd31dbaa9c7cfeb84`, an actual Python child wrote and flushed a marker during `Agent.solve`, then exited with code 23 before result persistence. A second process resumed the same run and called the subject again: two effects, one result row. The retained local receipt is `diana-139/uncommitted-child-baseline/report.json`, with wrapper `20261104T120525870635Z-uncommitted-child-baseline`.

The separate `redo-authority-baseline-v2/report.json` exercises actual direct and service runners. Direct append-only redo retained an old success when execution was interrupted before a new row, and retained a removed task after membership changed. Service redo deleted the prior rows first. Both excluded a prior success after a newly recorded failure, but neither route provides an authoritative new generation across all three cases. Wrapper `20261104T120455053429Z-redo-authority-baseline-complete-fixture` binds that clean baseline. Earlier launcher-fixture mistakes remain recorded separately.

## Authority and recovery

Each newly dispatched `(run_id, task_id, sample_index)` receives a random attempt ID. Before memory reset, sandbox acquisition for the task, or subject execution, the runner exclusively creates and flushes `<output>/<run_id>/attempt_admissions/<attempt_id>.json`. The record schema is `alphadiana.attempt-admission.v1`. These immutable records are required admission, not optional lifecycle telemetry or an additional score store. The existing Core run lease owns mutation of the directory.

Success and error rows carry the same top-level `attempt_id` and `run_id` in the authoritative result JSONL. On reopen, every retained admission must have exactly one structurally complete terminal row for the same run, task and sample. Missing, malformed, conflicting or duplicate attribution raises `alphadiana.results.attempts.UncertainAttemptError` before component setup or dispatch. Its `attempt_ids` and `attempts` identify the affected records. Unreadable admission data reports an unknown identity when it cannot safely recover one. Original files are retained.

A failed required write cannot authorize a retry. This includes a JSONL close error after bytes have reached disk: the runner does not append a contradictory error row or repeat the subject. A later reopen may establish that one complete attributable row exists and then apply normal completion rules. A derived task-view failure still uses the earlier `ResultViewWriteError` contract after canonical commit. Other owned tasks drain before an operation failure is surfaced.

An ordinary subject error whose terminal error row was committed remains an explicit failed attempt. Existing configured retry policy can dispatch another attempt with a new ID. A valid scored row remains checkpoint-complete, and normal resume makes no additional subject call. Supported rescore operations retain their separate output and do not dispatch a subject.

There is no force/retry flag for uncertain tracked attempts. Keep the original run for inspection; a deliberately distinct new `run_id` is a new evaluation, not recovery or proof of external cleanup. No automatic reconciliation of native descendants, remote resources, or unknown effects is implemented.

If the admission directory is absent, historical admission coverage is unknown. Existing legacy result readers and completion behavior remain usable, and old rows are not rewritten or assigned fabricated IDs. This compatibility path does not retroactively qualify unrecorded historical execution. New work dispatched through Runner always receives an admission record.

## Redo boundary

`redo_all=True` on an existing tracked history raises `TrackedRedoError` before setup, configuration replacement or result deletion. Select a distinct new run to recompute all tasks. The same refusal applies to direct and service callers. New empty runs can retain `redo_all=True`, and existing untracked legacy behavior is preserved without claiming a generation guarantee. No archival or generalized recovery framework is added.

## Validation and limits

- The focused Python 3.13 selection passed **62 tests, zero failures/skips**: attempt authority, committed-result failures, run ownership, service ownership, resume admission and rescore validity. Wrapper `20261104T121832595221Z-attempt-authority-terminal-write` records 4.02 seconds of pytest execution and an unchanged source fingerprint.
- The host-executed public DirectLLM pipeline passed **1 test, zero failures/skips** in 3.91 seconds, wrapper `20261104T122017390322Z-attempt-authority-api-host`. Its actual localhost HTTP fixture verifies that refused redo makes no new calls, a distinct second run retains both histories, rescoring does not call the subject, and analysis/export still works. It is not a real model evaluation.
- Initial focused receipts retain two fixture setup errors, then one missing scorer-metadata fixture error. They are not reported as passing product checks. The final tests use actual filesystem faults, real child exit and actual JSONL bytes; existing concurrent drain and legacy result tests remain in the selection.

This is process-crash and application-I/O evidence. It does not add a power-loss guarantee for historical JSONL, exactly-once remote effects, or proof that external resources stopped. The earlier full installed 3.10/3.13 matrices qualify their own frozen candidates; this later repair requires a fresh candidate and installed checks. Sandbox deployment before service job admission remains a separate open boundary.
