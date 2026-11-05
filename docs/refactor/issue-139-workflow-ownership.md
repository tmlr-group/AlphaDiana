# Issue 139: evaluation workflow ownership

Evaluation orchestration now lives in `alphadiana.workflows`. This mechanical
S6 slice moves the runner, batch runner, task dispatcher, rollout campaign and
its versioned API, single-rollout entry point, component registries,
observations, and experiment configuration/validation into that owner.
Sandbox mechanisms, native harnesses, scoring, result authority and analysis
remain in their existing packages.

The ten former `alphadiana.engine.*` implementation modules are exact module
aliases. The public engine package and configuration exports retain the same
objects. Historical trusted pickle globals, private monkeypatch targets and
third-party component registration therefore reach the canonical owner.
`CAMPAIGN_API_VERSION` remains 1. Configuration keys, root-path semantics,
evaluation criteria, retry/refusal policy and cleanup order are unchanged.

The complete implementation text was compared against
`adab3b962bf73ebd3ea4ae2ad3bd1346cdadf7c7`. Each moved body and each of the 64
updated production callers differs only by the ten explicit qualified import
owner substitutions. `workflow-relocation-static.json` records every mapping
and SHA-256, with digest
`d013c8795674df6d1155d24b7b53fb1e83a96155bf805bbd601c9cea137ba2b8`.
The configuration module retains the same directory depth; no resource is
relocated or replaced.

The host selection covering all engine and API tests passed **283 tests,
with nine explicit Podman/Linux native-runtime
opt-in skips**, in 15.92 seconds. The retained check is
`20261104T130030398431Z-workflow-relocation-host`. The earlier restricted-agent
attempt passed 229 tests and retained its 34 native process permission
failures and three missing optional CLI-package failures; those failures are
not rewritten as successful checks.

Fifteen ownership contracts exercise all aliases, public object identities,
legacy pickle lookup, actual registry/private patch lookup, versioned APIs
and both cold import orders. Review found that one new test assumed its own
checkout location. Its corrected assertion derives the expected root from
the imported configuration module, so copied installed-wheel tests exercise
the same invariant. The final focused run passed **15 tests, zero skips or
failures**, in 0.11 seconds, with receipt
`20261104T130456504151Z-workflow-owner-installed-path-correction`. No runtime
body changed after the host check.

These are scoped source checks. A newly frozen installed-wheel matrix,
installed Core clients and selected real native/external profiles remain
separate gates. The move does not complete S6 or S9 or establish server
acceptance.
