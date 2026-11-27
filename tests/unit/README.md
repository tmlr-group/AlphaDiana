# Unit tests by owner

The child directories follow Diana's runtime and operator boundaries. Start
with the directory that owns the changed behavior.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`analysis/`](analysis/README.md) | Exercise trajectory parsing, action protocols and evidence-to-report transformations with saved or constructed inputs. |
| [`api/`](api/README.md) | Exercise composition, command delegation, rescore behavior and result interfaces through Diana's supported entry points. |
| [`audit/`](audit/README.md) | These tests cover Auditor configuration, evidence decisions, verifier behavior, runner integration and the SkySynth KVStore benchmark and scorer. fixtures/ contains the controlled CPU probe. |
| [`benchmarks/`](benchmarks/README.md) | Check task construction, dataset contracts, candidate protocols and score handling for the supported benchmarks. |
| [`data_preprocess/`](data_preprocess/README.md) | Check catalog and task construction from fixture inputs. |
| [`harness/`](harness/README.md) | Exercise agents, process and provider boundaries, failures, tool sessions and training capture. |
| [`integrations/`](integrations/README.md) | Check how Apollo results and robotics evaluation requests map onto Diana interfaces. |
| [`measurement/`](measurement/README.md) | Check measurement contracts, calibration, batching and the saved results produced by measurement runs. |
| [`results/`](results/README.md) | Check persistence, reconstruction, score status and provenance for saved runs. |
| [`scorer/`](scorer/README.md) | Test Bio scoring and formal or mathematical answer checking through the corresponding scorer modules. |
| [`services/`](services/README.md) | Evaluation tests cover job and sandbox lifecycle. |
| [`setup/`](setup/README.md) | Check the operator setup security guard's decisions on fixture inputs. |
| [`workflows/`](workflows/README.md) | Check campaign APIs, durable result commits, attempt authority, feedback and single-rollout behavior. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
