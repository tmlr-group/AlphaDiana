# Saved Bio inspection and source-bound navigation

This increment extends #152 using two retained Bio provider exports. It does not
rerun models, tools or scorers and does not establish scientific effectiveness.

## Offline evidence boundary

The saved-provider v1 contract lives inside workflow evidence v1 as
saved_provider_trace. It declares task/sample/attempt/execution identity, a
content-addressed retained source, the native messages and individually saved
provider exchanges. The reader rejects identity mismatches, duplicate call or
return IDs, and incomplete response attribution. It never joins by equal text.

Produced tool returns and actual tool messages in saved requests are separate
data nodes. Their association requires an explicit call ID; changed content has
an unknown transformation rule. Repeated identical payloads with distinct IDs
remain distinct. The Bio adapter reports explicit errors and undeclared statuses,
candidate-cell sampling, and numerical agreement with published signed effects.
It does not turn agreement into controller lineage or supplied context into proof
of model-internal use. Snapshot extraction pointers/digests and original declared
paths are separate; original files have not been independently reverified.

Historical OTLP import timestamps are excluded from execution timing. The four
later STATE receipts total 4,407ms, whereas scout receipts total 32,568ms; neither
is a full workflow duration or a causal explanation of the episode gap.
Scout/controller materialization are not counted as agent tool calls.

The inspection import is unscored: published signed effects are retained as
predictions, without evaluator labels, regrading or a fabricated scientific score.
A continuous score contract with no measurement leaves binary rates and scientific
scores null. Dashboard summary schemas now permit these canonical nulls; binary
records retain their numeric values and an explicitly recorded zero duration stays
zero. The historical Core OpenAPI fixture remains intact; a separate summary schema
fixture records this intentional extension. All other recorded paths/schemas stay
unchanged.

## Current real acceptance

The server-side acceptance receipt records the content-addressed inputs, API
proofs, browser checks and package provenance; raw data stays outside the repository.

- Agent: 23 model calls, 20 tool calls; 5 explicit failures, 3 undeclared statuses.
- Agent+STATE: 24 model calls, 20 tool calls; 3 failures, 1 undeclared status.
- Both retain 502 published signed effects, including negative and zero values.
- STATE: 332 scout candidates, 4 later calls resampling 20 existing candidates,
  1,280 added candidate-cells, zero new candidate coverage; 332 final mean agreements.
- A 50,021-character native return is supplied as a 2,488-character page; a STATE
  return changes from 18,404 to 2,435. These are observed projections, not evidence
  that all native content reached the model.
- Each run has 19 call-ID-bound supplied observations in retained requests.
  A tool return without a later retained request is not given an invented consumer.

The original episode directories are unreadable to this account. Verified exported
snapshots support the checks above. No readable controller rule was available when
the user was asked; controller-to-published-output lineage remains Unknown.
Detailed API/browser reports and screenshots stay on A100.

## Remaining scope

This is saved single-execution inspection, not live OTLP ingestion, a persistent
cross-run search index, saved cohorts/views, large-trace incremental loading, or a
complete controller-materialization implementation of #153. It does not close
#152 or its parent integration issue.
