# Release validation matrix

## Validate the current checkout

Run these commands in Bash from the repository root after installing the CLI
profile. Set the [model endpoint variables](../getting-started/quick-start.md#1-point-the-agent-at-a-model)
for the configuration under test. Configs that use Docker, Podman, external task
data, or a native harness need their listed prerequisites before validation.

```bash
python3 scripts/validation/sync_experiment_configs.py --check

while IFS= read -r -d '' config; do
  alphadiana validate "$config" || exit 1
done < <(find configs/experiments/macro_runs configs/experiments/micro_runs \
  -name '*.yaml' ! -name '*_campaign.yaml' -print0)

python -m alphacore_cli.evaluation.campaign summary \
  --manifest configs/experiments/macro_runs/swe_bench_verified_sweagent_qwen35_27b_campaign.yaml
```

The compatibility check compares canonical and legacy YAML files. The CLI
checks configuration, provider registration, and any required runtime inputs.
Use the [current validation guide](../development/validation.md) for execution
evidence.

## Record candidate evidence

Record the candidate SHA, dependency versions, command, parsed-file count and
CLI outcomes separately. Classify missing runtime inputs explicitly. A parsed
YAML file is not a validated provider, and config validation is not execution.
Use [source and wheel validation](../development/validation.md) to exercise the
actual candidate. Dated results are retained by maintainers with their original
scope; they are not current release guarantees.
