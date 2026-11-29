# Run and inspect a local evaluation

Use the [CLI profile](installation.md#create-a-clean-environment) for all steps
below. The Python-only profile can run the fixture and inspect its files. This
example uses the real runner, numeric scorer and result store with a scripted
subject. It needs no model credentials, benchmark download or container.

## Execute, score and resume

From the Diana checkout, with the clean environment active, run:

<!-- quickstart-check: diana-run -->
```sh
quick_root="${quick_root:-$(mktemp -d)}"
python -I examples/evaluate_local.py --output "$quick_root/evaluation"
python -m json.tool "$quick_root/evaluation/example-summary.json"
```

The example solves one fixture task and opens the same run again. Its summary
must contain `records: 1`, `correct: 1`, `subject_calls: 1` and
`resume_unchanged: true`. The example checks that the second invocation neither
dispatches a second subject call nor alters the completed JSONL record.

| Output under `$quick_root/evaluation/` | What it proves |
| --- | --- |
| `example-summary.json` | Expected fixture counts and unchanged evidence after resume. |
| `local-example.jsonl` | The canonical attempt for task `sum`, including `score_status: valid_scored` and `correct: true`. |
| `local-example/run_manifest.json` | Identifies the run and its requested work. |
| `local-example/tasks/sum.json`, `local-example/lifecycle/sum.jsonl` | Task-level materialized result and lifecycle events. |
| `local-example/artifacts/` | Evidence available from the harness, including its normalized trace. |

## Read the saved result

With the CLI profile, analyze the JSONL after the fixture has finished:

<!-- quickstart-check: diana-analyze -->
```sh
alphadiana analyzer "$quick_root/evaluation/local-example.jsonl" \
  > "$quick_root/analysis.json"
python -m json.tool "$quick_root/analysis.json" >/dev/null
```

Success means `analysis.json` parses, lists the saved run as its source and
reports one scored and one correct observation in
`analyses.execution.tables.performance`. This step reopens the existing evidence.

### Export SVG figures and data

Select the **Plot exports** installation profile, then run the same fixture.
Use a new export directory:

```sh
alphadiana analyzer "$quick_root/evaluation/local-example.jsonl" \
  --output-dir "$quick_root/figures" --formats svg
```

The export writes `report.json` and `export.json`, plus SVGs and their
`*.data.json` values. In the fixture, check for `execution-accuracy.svg` and its
matching data file. The command reports skipped figures when evidence is absent.
For example, the scripted subject supplies no token probabilities for entropy.

## Troubleshoot and continue

| Symptom | What to check |
| --- | --- |
| `alphadiana: command not found` or `No module named alphacore_cli` | Confirm the active interpreter and select the CLI wheel plus `alphadiana[cli]`. |
| AlphaCore requirement conflict, wheel cannot be found, or export hash mismatch | Match the manifest and wheelhouse. For an editable AlphaDiana installation, also check its declared AlphaCore requirement. [Wheel setup](installation.md#create-a-clean-environment) · [Source requirements](installation.md#run-the-current-source-checkout) |
| `FileExistsError` from the fixture | Pass a new output path. The example itself exercises resume inside its owned run. |
| Real run has invalid status or absent score | Read the attempt and lifecycle records before comparing aggregates. Inspect the provider, scorer and harness diagnostics. [Scoring and results](../architecture/scoring-and-results.md) |

The [DirectLLM quick start](quick-start.md) adds an OpenAI-compatible endpoint
and access to the AIME dataset. Validate the config first, then run one task
with one sample. Inspect `results/<run_id>.jsonl` for a scorer-valid result
before analyzing it. The [OpenCode walkthrough](python-api.md#run-opencode-on-three-aime-tasks)
adds a Podman controller and its image build.

Record the candidate SHA, installed wheel identities, Python version and
observed outputs for each fresh validation. Earlier runs do not qualify a new
package combination. Public dependency availability is tracked in the
[installation guide](installation.md#install-the-package).
