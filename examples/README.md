# Executable public API examples

`evaluate_local.py` runs one deterministic custom subject through Diana's real
public runner, scoring and evidence APIs, then verifies that resume dispatches no
duplicate task. It uses no model, server, GPU or container. Its subject is a
labeled fixture; success demonstrates API composition and persistence only.

With the approved non-editable Core and Diana wheels installed:

```sh
python /path/to/AlphaDiana-dev/examples/evaluate_local.py --output /tmp/diana-example-new
```

The output directory must not exist. The script never modifies `sys.path` or
installs a package, so it can run outside the checkout against installed artifacts.
Real endpoint and native-service examples remain in `scripts/validation/` and
`docs/harnesses/examples/`; their explicit prerequisites and budgets still apply.
YAML experiment configurations live in `configs/experiments/` and acceptance
profiles in `configs/acceptance/`.
