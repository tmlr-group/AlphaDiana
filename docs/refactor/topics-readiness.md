# Topics readiness

Assessment for [#179](https://github.com/tmlr-group/AlphaDiana/issues/179).
Source baseline: Langfuse `be1ddf5d142712e8245d4216452b1b57dfc905dc`, package 4.77.0.

## Decision

Topics is **unavailable in the qualified native Diana profile**. Diana's SQLite
workspace does not include the upstream Topics runtime or a supported Topics
endpoint. Source availability does not establish deployment support or an
entitlement. No private gate, service deployment, embedding or inference was
activated for this assessment.

The existing A800 deployment is **unverified**. Reading it requires confirmation
of the node's role under the host safety policy. A later operator check must record
the deployed image digest, supported public capability/entitlement, migration
state and native-addon health. Source inspection cannot supply these observations.

## Source-linked readiness

| Area | Pinned primary evidence | Native decision |
| --- | --- | --- |
| Access | [topicsAccess.ts](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/web/src/features/topics/topicsAccess.ts): project enablement, internal/personal preview and permissions. | No supported entitlement is established; do not expose private enablement controls. |
| Public API | [API definition](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/fern/apis/server/definition/unstable/topics.yml) declares closed-beta unstable endpoints; [adapter](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/web/src/features/topics/server/publicApi.ts) checks project access. | No adapter is admitted. A future public adapter must handle continuation cursors even on empty pages. |
| Runtime | [Worker contract](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/worker/src/features/topics/README.md): migrated Postgres, ClickHouse, Redis and native/shared packages; internal controls are not a supported self-hosting surface. | These components are absent from the native CPU profile. |
| Native dependencies/license | [Native README](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/packages/native/README.md), [manifest](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/packages/native/package.json), [toolchain](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/packages/native/rust-toolchain.toml): private MIT package, platform-specific N-API, Node 24, Rust 1.98.0 and dependency-license reporting. | No binary or numerical implementation is copied. Later redistribution needs the complete license closure. |
| Models | [Worker contract](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/worker/src/features/topics/README.md): separate summary, embedding and naming models; embedding purpose/normalization/model compatibility. | Require separate provider approval and budget. Equal vector dimensions do not establish compatible spaces. |
| Historical evidence | [Web contract](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/web/src/features/topics/README.md): current-text views and submission-time selection resolution. | Freeze admitted public source bytes locally before any future submission. |
| Recovery/usage | [Worker contract](https://github.com/langfuse/langfuse/blob/be1ddf5d142712e8245d4216452b1b57dfc905dc/worker/src/features/topics/README.md): paid-output staging expires; a response-to-staging crash can repeat inference; absent pricing is unknown. | Retain attempt receipts and actual usage; reconcile unknown effects before resubmission. |

## Comparison perspectives

The upstream worker contract separates summaries, embeddings, fitted clusters,
generated names, serving assignments and display coordinates. Its publication
and recovery responsibilities must remain distinct in an integration.

Diana's [failure annotations](../../alphadiana/analysis/failure_annotations.py) use
overlapping SD/RC/TE/VF/OR categories supported by source quotes.
[Insight claims](../../alphadiana/analysis/insights/claims.py) use denominator ledgers
and falsifiers; [case selectors](../../alphadiana/analysis/insights/cases.py) preserve
regression, rescue and operational-error anchors. Missing annotations remain
missing. The archived keyword baseline is not the production comparison method.

The project inference is that Topics could supply exploratory groupings while
Diana retains source and measurement authority. This is an integration judgment,
not an upstream author endorsement or measured semantic-quality result.

## Reproducible fixed-cohort comparison

1. Freeze an ordered admitted public cohort: exact `run_id`, physical `line`, row
   `sha256`, projected bytes, source watermark, projection version, split and
   exclusion reasons. Save the cohort digest before running either method.
2. Freeze taxonomy/insight configuration and reuse saved annotations. Report quote
   validity, annotation coverage, category overlap, outcome denominators and exact
   case links. New model annotations require a separate budget.
3. For a separately admitted Topics trial, freeze facet/prompt versions, all three
   model identifiers, vector purpose/normalization, seed, fitting parameters,
   time window and deployment/API versions. Resolve labels before dispatch.
4. Account for each item as excluded, insufficient input, non-applicable, failed,
   awaiting a map, outlier or assigned. Report coverage against the full cohort
   and eligible subset. Keep later unpositioned assignments separate.
5. Compare taxonomy distributions and saved insight cases within groups. Review
   supporting quotes, counterexamples and mixed-outcome groups. Use reviewed
   source outcomes for quality judgments; names and 2D proximity aid exploration.
6. Test fixed-cohort repeatability under declared seeds, then a declared cohort
   perturbation. Report member overlap, outlier changes, split/merge identities
   and reviewed exemplar stability. A changed embedding space is a separate trial.
7. Admit physical calls, output/embedding tokens, price catalog/version and a
   currency ceiling before dispatch. Save actual per-attempt usage, priced
   coverage, failures and unknown amounts; token limits are not observed usage.
8. Publish configuration/cohort digests, returned memberships, human reviews and
   incomplete states. Preserve historical public snapshots alongside current
   links. State retention policy before copying evidence.

## Constructed contract fixture

[`topics-contract.json`](../../tests/fixtures/topics-contract.json) is hand-authored.
Its memberships and coordinates test identity, state accounting and recovery
expectations only. They provide no semantic clustering evidence and request no
provider, embedding, gate or service.

A previous published map remains visible while a replacement is incomplete.
Reopening a completed receipt returns its saved outcome. An uncertain paid effect
requires reconciliation. Coordinates remain attached to their original map;
later online assignments receive no fabricated positions.

## Supported next step

Use native saved-source filtering, reviewed taxonomy and deterministic insight
case selection now. A semantic Topics trial requires a supported deployment/API
path, admitted public projection and a separate explicit model/currency budget.
This readiness assessment does not authorize that trial.
