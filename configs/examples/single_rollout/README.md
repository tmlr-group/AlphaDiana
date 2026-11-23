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
