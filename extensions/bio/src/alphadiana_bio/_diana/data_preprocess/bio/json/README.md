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
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio data preparation](../README.md).
