# Behavior insights

Build evidence corpora and source-linked cases, evaluate claims and turn the
results into behavior reports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`cases.py`](cases.py) | Deterministic case anchors for behavior insight claims. |
| [`claims.py`](claims.py) | Falsifier-backed mechanism claims for offline behavior insight analysis. |
| [`corpus.py`](corpus.py) | Corpus inventory contracts for offline behavior insight analysis. |
| [`reports.py`](reports.py) | Behavior insight report renderers and artifact writers. |

## Evidence-to-claim flow

- `corpus.py` binds the selected population; `cases.py` creates source anchors; `claims.py` checks support and falsifiers.
- `reports.py` renders the resulting report. Claims must retain the population, denominator, and linked evidence that support them.

## Sample selection

Current insights use the latest persisted attempt for each task and sample,
including failures. JSONL is authoritative when present. Task JSON is a fallback
for older exports without JSONL; its complete sample list is retained.
[Result statistics](../../results/statistics.py) owns the selection rule.
Denominators, cases and extracted events consume the same selected records.
The explicit historical keyword interface keeps its original population policy.

## Verification

Use [tests for this capability](../../../tests/unit/analysis/README.md) to select affected tests.

Parent guide: [Saved-run analysis](../README.md).
