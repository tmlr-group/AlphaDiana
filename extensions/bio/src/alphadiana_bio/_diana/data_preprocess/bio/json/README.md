# STATE readout precheck schemas

These generated JSON Schemas define the structure of precheck specifications
and decisions. Populated decision records are produced by the owning precheck
workflow; the schemas themselves contain no execution outcome.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`state_readout_precheck_decision.json`](state_readout_precheck_decision.json) | JSON Schema for StateReadoutPrecheckDecision; describes valid records, not measured outcomes. |
| [`state_readout_precheck_spec.json`](state_readout_precheck_spec.json) | JSON Schema for StateReadoutPrecheckSpec; describes valid records, not measured outcomes. |

## Domain contract and usage

- These JSON files are generated schemas for precheck specifications and decisions.
- A schema describes valid record structure. It is not a populated precheck decision or validation result.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Bio data preparation](../README.md).
