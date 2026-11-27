# Auditor example profiles

[kvstore.yaml](kvstore.yaml) runs two SkySynth KVStore cases.
[kvstore_suite.yaml](kvstore_suite.yaml) runs the full six-case acceptance suite.
Both profiles enable the optional Auditor stage.

See the [Auditor integration guide](../../../docs/benchmarks/kv-auditor.md) for
the required images, upstream checkout and environment variables.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`kvstore.yaml`](kvstore.yaml) | Experiment recipe: kvstore; inspect its benchmark, agent, and runtime inputs. |
| [`kvstore_suite.yaml`](kvstore_suite.yaml) | Experiment recipe: kvstore suite; inspect its benchmark, agent, and runtime inputs. |

## Candidate and evaluator separation

- The two-case and six-case suites use neutral candidate identifiers. Preparation keeps labels and ground truth on the evaluator side.
- Use the existing preparation helper and KV Auditor procedure. Do not expose defect labels or evaluator manifests to the subject.
- Record completed probes and their receipts separately from the original benchmark score.

Parent guide: [Example run profiles](../README.md).
