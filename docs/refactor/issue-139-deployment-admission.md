# Issue 139: deployment admission and worker ownership

Before this repair, `deploy_and_run` and deployment-backed resume started a
SandboxManager daemon thread before the evaluation job's required history write.
A real filesystem failure at `.jobs.json.tmp` rejected the request after that
thread had already written an external-effect fixture. The retained baseline
`20261104T124208091265Z-deploy-before-admission-baseline-absolute` fails at that
effect assertion; the test joins its owned threads.

The service now reserves a deployment ID without executing it. The existing
JobManager commits the request and ID before starting its owned worker. That
worker acquires the actual Runner run lease and checks retained attempt/redo
authority before any deployment. It commits `deployment_state=dispatching`,
then executes the deployment synchronously in the same worker. There is no
second detached deployment thread in this evaluation path.

The job stays `pending` during deployment. A successful local deployment returns
its sandbox/gateway identity, which is retained in `deployment_result` with
`deployment_state=finished` before evaluation setup. `finished` describes the
local deployment routine; it does not mean the remote resource was destroyed.
The existing remote lifetime/auto-clear configuration remains unchanged.

Cancellation retains the legacy `cancelled` status and requests graceful drain.
Close keeps both directory and run ownership while an admitted deployment is
still executing; a bounded close can report a timeout and be retried. Once the
deployment returns, a cancelled job does not set up or dispatch its subject.
Neither cancellation nor local thread completion asserts remote cleanup.

An incomplete, failed or unacknowledged deployment is `unknown`. Reopening a
persisted `dispatching` record converts it to `unknown`. `UncertainDeploymentError`
exposes the job and deployment IDs and refuses automatic resume or another
same-run service admission. Unknown records cannot be hidden by an older
successful job during deduplication, inferred complete from old result rows,
or removed through job/run deletion. The evidence is retained. A distinct run
is an explicit new operation, not recovery or proof that old resources stopped.
Legacy interrupted/failed/cancelled deploy-and-run histories without deployment
tracking also refuse automatic redeployment; their serialized status is retained.

Admission or deployment-start persistence failure prevents deployment. A failed
completion acknowledgement prevents evaluation and leaves the outcome unknown.
Atomic resume replacement still preserves the prior request and logs when its
admission fails. No generic force-retry, external cleanup protocol or second
status database was added.

The explicit manual `deploy_sandbox` operation retains its existing behavior.
The compatibility `create_job_after_deploy` path can still wait for a separately
created deployment; it does not acquire ownership of that pre-existing operation.
The new owned path is selected by service deploy-and-run/resume. Public dashboard
API version 1 remains valid; the typed uncertainty error is an additive export.

## Validation

The final source gate passed **54 tests, zero failures/skips** in 2.92 seconds,
including actual process crash, persisted effect, live run contention, tracked
attempt/redo refusal, state-write failures, cancellation and service aliases.
Its receipt is `20261104T125330131894Z-owned-deployment-admission-final-guard-order`.
The host integration selection passed **64 tests, zero failures/skips** in
9.69 seconds at `20261104T125459767927Z-owned-deployment-integration-host`.
Both used unchanged source fingerprint
`c4941bd122422c777e4d8cd3485b5c2491d3b4941a951729693bfa1a7d78e953`.
The independent review binds the same six source/test files in
`deployment-admission-independent-review.json`; `deployment-admission-source-proof.json`
binds the focused receipt and baseline.

Earlier fixture failures remain retained: a registry override ran before the
built-in decorator loaded, three fixture configurations omitted required fields,
and one assertion expected the uncertainty guard ahead of the already-draining
manager guard. Corrections changed those tests, not production acceptance rules.
New test formatting and the clean affected modules pass Ruff; the three copied
legacy lint findings documented in the service move remain unchanged.

These are real local authority/process tests with a bounded external-effect
fixture. They do not qualify live ROCK, model execution, remote cleanup,
power-loss durability, the final installed combination or complete Mac acceptance.
