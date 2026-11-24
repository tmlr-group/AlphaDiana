# Source attribution and migration boundary

The original-verifier adapter, data-only RPC codec, catalog provenance and
preparation logic were migrated from release-owner/AlphaHebe commit
`af51334e63cbc09cca8f70ca6516509b0976c89d` under Apache-2.0. The candidate-only
runtime under `alphadiana.harness.native_program` has the same source attribution.
Both repositories use Apache-2.0; the repository LICENSE remains applicable.

Upstream SkyDiscover/EvoX evaluator, seed and data assets are not vendored here.
Users provide a clean exact-revision checkout and separately hash-bound assets.
Their upstream licenses and attribution remain with those assets.

This change transfers measurement ownership, not AlphaHebe optimization methods,
artifact histories, search budgets, promotion decisions or credentials. Native
runtime and process-record identities are Diana-owned new schemas; older Hebe
experiments require their frozen original runtime for resume. Do not treat the
new module path as identity-equivalent to historical execution receipts.
