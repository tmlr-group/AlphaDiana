# Evaluation service ownership and durable admission

This S2/S6 repair precedes moving the evaluation service out of its historical dashboard package. It retains the existing job-history format and legacy `status` values. It does not claim completion of interrupted external-attempt recovery.

The clean `ca38b7c8` baseline reproduced three failures with real local files and background threads: an unwritable `.jobs.json.tmp` still allowed a worker to start without any durable request; two managers for the same directory overwrote each other's independent job snapshots; and malformed history was accepted as empty and replaced. The workers in this witness only wrote owned marker files, with no model, network or scientific runtime.

## Ownership contract

Constructing `JobManager` acquires Core's nonblocking `FileLease` on `<canonical-results-dir>/.jobs.lock` before loading history. The directory uses the same expansion and physical-path resolution as the result store. A second owner, including another process or a symlink alias, refuses before interpreting active records as interrupted. Failed history loading releases the acquired lease and preserves the original bytes. Historical inspection that needs no writer should use `DataLoader` or result readers instead of constructing another service owner.

This service-directory lease protects the `.jobs.json` writer. The existing per-run lease at `.run-leases/<run_id>.lock` separately protects evaluation dispatch and destructive redo. They are distinct authorities: the service can hold its directory lease while a runner holds a run lease. Neither lock is deleted during cleanup.

Normal and deploy-wait job admission share one boundary: create the masked request record and cancellation event, persist the request, then start a tracked worker under the same manager lock. A failed required write rolls back the in-memory admission and starts no worker. A thread-start failure retains the already-admitted request as failed with no execution claim. Failure to persist the worker's starting state also prevents the target from running. Cancellation persistence must succeed before the public cancel operation signals the worker.

`JobManager.close(timeout=None)` and `DashboardService.close(timeout=None)` stop new admission, request graceful cancellation, join owned evaluation/deploy-wait workers, persist their final state and only then release directory ownership. Passing a finite timeout permits bounded shutdown: a still-live worker raises `TimeoutError` and keeps the lease, so the caller can retry close after the worker drains. A final persistence failure also retains ownership. Calling close from an owned worker refuses rather than self-joining. The Core GUI transport must invoke the provider's close hook on shutdown; its implementation and installed acceptance are tracked separately.

`JobStatus.worker_state` is additive:

| Value | Meaning |
| --- | --- |
| `not_started` | Request admitted, worker has not entered execution |
| `running` | This service's tracked Python worker entered |
| `draining` | Cancellation requested while the worker has not joined |
| `drained` | The tracked Python worker ended and was observed as such |
| `unknown` | No current owned-worker evidence, including recovered active history |

The legacy `cancelled` status remains cancellation intent. It is not redefined as termination. `drained` does not prove that remote calls, native descendants, deployed sandboxes or unrelated analysis workers terminated. Those owners and evidence remain separate. Recovered active jobs retain `interrupted`; recovered cancelled/draining workers retain legacy `cancelled` with `worker_state=unknown`. An OS lease released by a crash is not recovery authorization.

## Validation and limits

The final focused Python 3.13 selection passed **46 tests, 0 failures or skips**, including **13 new service cases**, prior run ownership and committed-result cases, pool lifecycle and rescoring validity. It verifies an actual competing interpreter, alias contention, real filesystem admission failures in both entry points, corrupt-history byte preservation, real threaded timeout/drain, cancellation write rollback and worker-start failures. The first selection had 23 passing cases and two old fixture failures because construction now creates the owned canonical directory; setup now allows that existing directory and explicitly closes test managers. That attempt is retained.

Ruff passed on the affected runtime/tests with the two pre-existing unused local imports in `refresh_progress` excluded. The independent reviewer read the complete admission, recovery and shutdown paths; no independent rerun is claimed. [The validation record](issue-139-service-ownership-validation.json) indexes exact receipts and source hashes.

The minimal source profile has no GUI distribution, so its relocated HTTP/layout case is not an installed-client pass claim. Current candidate Core GUI shutdown plus Diana service installation still require the exact combined artifact check. The earlier frozen `9d3bf157` full matrices passed 2,155 tests with 76 skips on each Python version, but predate this change. No new full-matrix or real model/native acceptance is inferred here.

Unknown interrupted subject attempts, explicit retry versus resume, transactional replacement of historical jobs, and native resource reconciliation remain separate S6 work. Do not erase those requirements by labeling this ownership slice or the whole issue complete.
