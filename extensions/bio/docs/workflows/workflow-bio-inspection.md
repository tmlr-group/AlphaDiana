# Saved Bio inspection and source-bound navigation

Diana can inspect retained Bio provider exports offline: it links each tool
call, tool return and model request by explicit IDs and shows the Bio outcomes,
without rerunning models, tools or scorers. Inspection does not establish
scientific effectiveness.

Readers: `alphadiana_bio._diana.results.bio.saved_episode` and
`alphadiana_bio._diana.results.bio.observations`, on top of
`alphadiana.results.inspection`.

## Evidence contract

The saved-provider v1 contract is stored inside workflow evidence v1 as
`saved_provider_trace`. It declares:

- task, sample, attempt and execution identity;
- a content-addressed retained source;
- the native messages and each saved provider exchange.

The reader rejects identity mismatches, duplicate call or return IDs, and
incomplete response attribution. It never joins records by equal text.

### Linking rules

- Produced tool returns and the tool messages in saved requests are separate
  data nodes. They are linked only by an explicit call ID.
- If the content changed between the two, the transformation rule is recorded
  as unknown.
- Repeated identical payloads with distinct IDs stay distinct.
- A tool return without a later retained request is not given an invented
  consumer.
- Snapshot extraction pointers/digests and the original declared paths are kept
  separately; the original files are not independently reverified.

### What the Bio adapter reports

- Explicit errors and undeclared statuses.
- Candidate-cell sampling.
- Numerical agreement with published signed effects.

It does not turn agreement into controller lineage, or supplied context into
proof that the model used it internally.

### Timing and scoring

- Imported OTLP timestamps are excluded from execution timing. Receipt totals
  are neither a full workflow duration nor a causal explanation of gaps between
  episodes.
- Scout and controller materialization are not counted as agent tool calls.
- The import is unscored: published signed effects are kept as predictions,
  without evaluator labels, regrading or a fabricated scientific score.
- A continuous score contract with no measurement leaves binary rates and
  scientific scores `null`. Dashboard summary schemas permit these canonical
  nulls; binary records keep their numeric values, and an explicitly recorded
  zero duration stays zero.
- The Core OpenAPI fixture is unchanged; a separate summary-schema fixture
  records this extension. All other recorded paths and schemas are unchanged.

## Acceptance on real exports

Acceptance used two retained Bio provider exports (Agent and Agent+STATE). The
receipt records the content-addressed inputs, API proofs, browser checks and
package provenance; raw data, detailed API/browser reports and screenshots stay
outside the repository.

| Check | Agent | Agent+STATE |
| --- | --- | --- |
| Model calls / tool calls | 23 / 20 | 24 / 20 |
| Explicit failures / undeclared statuses | 5 / 3 | 3 / 1 |
| Published signed effects retained (incl. negative and zero) | 502 | 502 |
| Call-ID-bound supplied observations in retained requests | 19 | 19 |

STATE in the Agent+STATE run:

- 332 scout candidates; 4 later calls resampled 20 existing candidates, adding
  1,280 candidate-cells and no new candidate coverage; 332 final mean
  agreements.
- The four later STATE receipts total 4,407 ms; scout receipts total 32,568 ms.

Observed projections (not evidence that all native content reached the model):

- a 50,021-character native return supplied as a 2,488-character page;
- a STATE return reduced from 18,404 to 2,435 characters.

Limits of this acceptance:

- The original episode directories were not readable; the checks used verified
  exported snapshots.
- No readable controller rule was available, so controller-to-published-output
  lineage remains Unknown.

## Out of scope

This is inspection of one saved execution. It is not:

- live OTLP ingestion;
- a persistent cross-run search index;
- saved cohorts or views;
- incremental loading of large traces;
- a complete controller-materialization implementation.
