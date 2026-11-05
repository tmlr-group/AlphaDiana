# Issue 139: evaluation service ownership

The evaluation application's canonical Python owner is now
`alphadiana.evaluation_service`. This mechanical S6 slice moves service
composition, job management, analysis workers, result readers, service models
and sandbox management out of the dashboard presentation package. It does not
change their lifecycle or admission behavior.

`alphadiana.dashboard.api` remains the version 1 public entry point used by
existing Core clients. That module and the six former backend implementation
modules alias their canonical module objects. Public objects, private patch
lookups and trusted historical pickle globals therefore resolve to the same
implementation. The old analysis worker's module entry point still forwards
to the canonical worker. HTTP presentation adapters remain in
`dashboard/backend`.

The implementation bodies were compared to source
`4682ec4bff7c79b22a70b8157dd773de16f6cf7f`: only business import prefixes and
three parent-depth expressions changed. Those expressions preserve the same
physical project, dotenv and deploy resource locations after relocation.
Package resource contents and evaluator criteria did not change.

Eleven new contract cases cover exact module/object identity, legacy private
patches and pickle lookup, resource defaults, real service close and cold
package import. A broader source selection passed 85 cases; its two failures
were missing optional CLI packages in the minimal development environment,
and seven setup errors were restricted localhost access. The separate host
selection passed **64 tests, zero failures/skips**, covering the shared main
contract, actual HTTP review cases, analysis subprocesses/shutdown and legacy
layout. These are scoped source checks, not a new full installed matrix.

The task evidence retains the exact source mapping and hashes in
`evaluation-service-relocation-proof.json`, the host check
`20261104T123222283718Z-evaluation-service-ownership-host`, and the independent
`evaluation-service-move-independent-review.json`. No reviewer rerun was
needed for the mechanical body comparison.

`git diff --check` passed. The changed-path Ruff check reports three existing
unused-import/variable diagnostics copied with `job_manager` and
`sandbox_manager`; checking their exact previous bodies reproduces them.
`evaluation-service-inherited-lint.json` retains that comparison. This move
does not claim a clean Ruff result or silently alter the copied bodies.

Sandbox deployment can still start before durable evaluation-job admission.
That known behavioral gap is explicitly outside this move and must be repaired
and tested separately before Mac acceptance. Existing unknown-attempt refusal,
service writer ownership and graceful worker drain remain in force. No S6 or
S9 completion, external cleanup, server acceptance or issue closure is claimed.
