# Bio workflows

[Bio example](bio_example.py) composes the scoring example. Use the [BioLLM batch guide](../../../../docs/analysis/biollm-batch.md) for batch exports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio_example.py`](bio_example.py) | Run an explicitly constructed PerturbHD comparison without a model or GPU. |
| [`biollm_batch.py`](biollm_batch.py) | Write reopenable reports for the BioLLM saved-embedding evaluation recipes. |
| [`biollm_clustering.py`](biollm_clustering.py) | Evaluate a saved BioLLM cell embedding and reopen its clustering report. |
| [`pertpy_distance.py`](pertpy_distance.py) | Run the pertpy energy-distance recipe and reopen its saved matrix. |

## Domain contract and usage

- Workflow entry points create reopenable outputs for the constructed Bio example, saved BioLLM reports, and saved energy-distance analysis.
- Use saved output artifacts to inspect results; console messages alone are not the result authority.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
