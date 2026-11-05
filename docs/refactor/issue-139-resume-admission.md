# Resume replacement admission

The service previously removed a historical job before constructing and persisting its replacement. A log-directory failure therefore left an empty durable job history; a snapshot write failure removed the in-memory request. Restoring environment references also modified the original nested request through a shallow copy. These were reproduced against `d6f14e4bd3207c1533be4b310ed88ee601a8cab7`, before changing runtime code.

Resume now deep-copies the saved request. JobManager accepts an optional `replace_job_id` on its existing normal and deploy-wait creation operations. Under the directory owner's lock it requires the previous request to exist, retain the same run, and be eligible for resume with no live worker. It prepares the new log, replaces the request in one persisted snapshot, and only then starts the new worker. A failed log setup or snapshot restores the previous in-memory record and retains the original history/log bytes. A failure after successful admission retains the newly admitted failed request; it does not falsely assert that admission never occurred. The previous log file is retained as evidence after replacement.

This change preserves the existing status values, run identity, `redo_all=False` resume behavior, masking, and valid-result completion rules. It does not turn a resumed job into authorization to replay an unknown subject effect. Durable uncertain-attempt recovery remains a separate S2/S6 requirement. Sandbox deployment also still starts before the service's deploy-wait admission; that external dispatch/cleanup boundary is explicitly open.

The new five-case regression uses real filesystem conflicts and an actual marker worker. It checks failed log setup, failed snapshot, atomic worker-visible replacement, unchanged credential references, and invalid replacement refusal through both creation methods. The final affected selection passed **39 tests, 0 failures/skips** on Python 3.13.18. This is source evidence in the fresh minimal Diana development environment, not an installed or full-matrix result. A pre-existing `datetime.utcnow()` deprecation warning remains.

Retained local receipts under `.refactor/evidence/diana-139/`:

- `20261104T115047834735Z-resume-replacement-baseline`: all three initial regressions fail on unchanged runtime, exposing the original defects.
- `20261104T115150084367Z-resume-replacement-focused`: 30 passed after the bounded repair.
- `20261104T115333195020Z-resume-replacement-final-focused`: 39 passed, including committed-result and run/service ownership checks; source fingerprint `4212222e9109766dba01d236b6833e93d451d1e095485fe9832b25e2f20d2601` unchanged during execution.

Independent review read both service callers, the admission rollback/start boundary and all five new cases, with no blocking finding. No reviewer execution or environment mutation was used to claim these results. The full installed matrices for the earlier published candidate remain historical; a later frozen package must qualify this additional change.
