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

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`ci/`](ci/README.md) | The example workflow shows how a consumer can check the installed native workspace boundary. |
| [`evaluate_local.py`](evaluate_local.py) | Deterministic composition, scoring, saved-artifact reopening, and resume without a model service. |
| [`flashinfer_direct.py`](flashinfer_direct.py) | Explicitly admitted GPU kernel evaluation using the pinned FlashInfer integration. |

## Running and interpreting examples

- Run `python examples/evaluate_local.py --help` before the deterministic example. Use a fresh output directory for the first run.
- That example exercises real Diana composition, scoring, persistence, and resume with deterministic subject output.
- `flashinfer_direct.py` uses the documented GPU prerequisites and explicit execution admission. Its requirements differ from the local fixture.
- The `ci/` directory contains a consumer template, not active repository automation.

Parent guide: [AlphaDiana repository](../README.md).
