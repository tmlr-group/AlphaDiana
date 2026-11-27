# Single-rollout examples

These configurations use benchmark and scorer keys registered by AlphaDiana.
Install the selected benchmark and harness extras and set the runtime variables
declared by the YAML. [Single-rollout setup](../../../docs/getting-started/single-rollout.md#prerequisites)

## deepseek_ale_bench.yaml

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/deepseek_ale_bench.yaml \
  --output result.json
```

## deepseek_evox_problems.yaml

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/deepseek_evox_problems.yaml \
  --output result.json
```

## deepseek_hle_verified.yaml

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/deepseek_hle_verified.yaml \
  --output result.json
```

## pi_ale_bench.yaml

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_ale_bench.yaml \
  --output result.json
```

## pi_evox_problems.yaml

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_evox_problems.yaml \
  --output result.json
```

## pi_hle_verified.yaml

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_hle_verified.yaml \
  --output result.json
```

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deepseek_ale_bench.yaml`](deepseek_ale_bench.yaml) | Experiment recipe: deepseek ale bench; inspect its benchmark, agent, and runtime inputs. |
| [`deepseek_evox_problems.yaml`](deepseek_evox_problems.yaml) | Experiment recipe: deepseek evox problems; inspect its benchmark, agent, and runtime inputs. |
| [`deepseek_hle_verified.yaml`](deepseek_hle_verified.yaml) | Experiment recipe: deepseek hle verified; inspect its benchmark, agent, and runtime inputs. |
| [`pi_ale_bench.yaml`](pi_ale_bench.yaml) | Experiment recipe: pi ale bench; inspect its benchmark, agent, and runtime inputs. |
| [`pi_evox_problems.yaml`](pi_evox_problems.yaml) | Experiment recipe: pi evox problems; inspect its benchmark, agent, and runtime inputs. |
| [`pi_frontier_cs.yaml`](pi_frontier_cs.yaml) | Experiment recipe: pi frontier cs; inspect its benchmark, agent, and runtime inputs. |
| [`pi_hle_verified.yaml`](pi_hle_verified.yaml) | Experiment recipe: pi hle verified; inspect its benchmark, agent, and runtime inputs. |

## Controller-facing execution

- Six profiles cross DeepSeek or Pi with ALE, EvoX, or HLE; `pi_frontier_cs.yaml` adds the Frontier-CS path. Each executes one selected task through the existing Runner.
- Invoke `python -m alphacore_cli.evaluation.single_rollout --help` for the input and output options.
- Prepare the benchmark and selected native harness first. These profiles are separate from multi-task campaigns and require their normal provider credentials.

Parent guide: [Example run profiles](../README.md).
