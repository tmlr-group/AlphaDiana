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
| [`deepseek_ale_bench.yaml`](deepseek_ale_bench.yaml) | `ale_bench` tasks with `deepseek_harness`; scorer `ale_bench`. |
| [`deepseek_evox_problems.yaml`](deepseek_evox_problems.yaml) | `evox_problems` tasks with `deepseek_harness`; scorer `evox_problems`. |
| [`deepseek_hle_verified.yaml`](deepseek_hle_verified.yaml) | `hle_verified` tasks with `deepseek_harness`; scorer `hle_verified`. |
| [`pi_ale_bench.yaml`](pi_ale_bench.yaml) | `ale_bench` tasks with `pi`; scorer `ale_bench`. |
| [`pi_evox_problems.yaml`](pi_evox_problems.yaml) | `evox_problems` tasks with `pi`; scorer `evox_problems`. |
| [`pi_frontier_cs.yaml`](pi_frontier_cs.yaml) | `frontier_cs` tasks with `pi`; scorer `frontier_cs`. |
| [`pi_hle_verified.yaml`](pi_hle_verified.yaml) | `hle_verified` tasks with `pi`; scorer `hle_verified`. |

## Controller-facing execution

- Six profiles cross DeepSeek or Pi with ALE, EvoX, or HLE; `pi_frontier_cs.yaml` adds the Frontier-CS path. Each executes one selected task through the existing Runner.
- Invoke `python -m alphacore_cli.evaluation.single_rollout --help` for the input and output options.
- Prepare the benchmark and selected native harness first. These profiles are separate from multi-task campaigns and require their normal provider credentials.

Parent guide: [Example run profiles](../README.md).
