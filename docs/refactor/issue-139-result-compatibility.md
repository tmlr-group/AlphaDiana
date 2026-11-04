# Issue 139: result compatibility and offline installation

The frozen result fixture was produced by the actual status/statistics modules
from integrated baseline `5f3ff1f55ece2e3dbe7d0118d8781bf63a129f8b`.
It records named and count-only task manifests, latest persisted attempts,
success followed by failure, timeouts, empty results, verifier failures and
out-of-plan tasks. The new tests load those rows through the public artifacts
reader and compare complete status, reliability and denominator projections.
They also verify that analysis preserves the original JSONL bytes and records.
This does not permit tracked in-place redo or replay an uncertain attempt.

The fixture is `tests/integration/fixtures/issue139_frozen_results.json`,
SHA-256 `43bfe45a95844599b6df3ccf6776f50f6519c89eb4937ea17f6d88e515c211cc`.
The current status/statistics code matches that baseline except for the
previously reviewed type-only `ExperimentConfig` import relocation. No result
schema, scorer, validity rule or aggregation algorithm changed in this slice.

The host selection passed **71 tests, zero failures/skips**, in 11.93 seconds:
`20261104T134643670938Z-final-compatibility-host`. It combines the frozen cases
with existing rescore validity, committed-result persistence, logprob attribution,
shared-main contracts, regression and general-analysis tests. An earlier
restricted-agent attempt is retained with 13 passes and ten socket-permission
failures; it is not reported as a product failure or passing full gate.

Architecture navigation now names the canonical workflows and evaluation
service. It describes append-only result history, the latest persisted attempt
view and explicit uncertain-recovery refusal. Core GUI remains the presentation
owner. Existing compatibility imports and resources remain available.

The combination, registry and manual publication workflow exactly match approved
Core foundation `ea2723d496762a4d0f3adf02f671169513e401fb`. The combination SHA-256
is `92460df8f9b02eef1920255054fce2088ebf05d827f08004823299458df84795`.
The approved offline bundle's Diana wheel is historical; these pins do not
relabel it as this refactor's candidate. Multi-provider candidates still use
Core's separate validation/export process before approval. Registry publication
requires an explicit manual input that defaults to false.

The production offline installation entrypoint selection passed **13 tests,
zero failures/skips**, in 3.39 seconds with the verified foundation bundle:
`20261104T135227108285Z-approved-foundation-installer-host`. Both host selections
record unchanged source fingerprint
`6b4fc21651e350475b867fa570881d1e00414153ea0d1c236183ef9e92e3208e`.
Independent source review is `final-compatibility-independent-review.json`,
SHA-256 `8395efc1655b9f008c562c28d79fbd408d40a2a27f1edfec36ffa6c2c5bf3b9d`;
its then-pending installer gate is closed by the separate receipt above.

Fresh final installed Python 3.10/3.13 suites, current provider/client resources,
external-adapter requalification and selected local native runtime lanes remain
required. A source pass does not establish those gates. Mac-hosted Linux process
tests and a real rootless Podman VM are distinct from native Darwin execution;
their image/tool prerequisites must be satisfied before counting the affected
skips as covered. No GPU/server acceptance, registry access change or issue
closure is claimed.
