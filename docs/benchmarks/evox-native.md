# EvoX: pinned original verifiers with native candidate execution

Diana owns task loading, original-verifier scoring and isolated candidate
execution for prepared EvoX catalogs. It does not run an optimization loop or
decide which harness version to promote. AlphaHebe or another caller can submit
successive harness outputs through the same Diana API.

## Ownership and task coverage

`alphadiana/benchmarks/evox/` contains the built-in benchmark/scorer registered as
`evox_native`, the catalog loader/preparer and data-only wire codec.
`alphadiana.harness.native_program` owns candidate execution, resource checks and
exact process cleanup. Neither imports AlphaHebe or AlphaApollo.

Original problem statements, seed programs, verifier trees and data remain in a
caller-provided pinned SkyDiscover checkout and prepared asset directories. The
catalog verifies exact Git cleanliness/revision and individual file/tree hashes;
it is not a copy of the original data into the Diana package.

The migrated adapter covers the existing prepared task interfaces:

- Math: signal processing, 2D/3D min-max distance, square/rectangle circle
  packing, triangular/convex Heilbronn and third autocorrelation inequality.
- Systems: PRISM placement, EPLB expert balancing, Cloudcast, LLM-SQL prefix
  layout and transaction scheduling.
- ARC-AGI-2: explicitly prepared training task and separately bound final audit.

The loader accepts prepared task IDs, not a hardcoded whitelist or an automatic
claim of complete paper coverage. The no-execution preparation CLI currently
builds **only square Circle Packing**. Other tasks need their original prepared
catalog/data/interface bindings; no data is silently reduced or downloaded.

## Prepare an original Circle Packing catalog

Install the checkout and native extras in your own Python environment:

```sh
python -m pip install -e '.[evox-native]'
```

Linux needs `bwrap`, `cc`, runtime `libseccomp.so.2` and permitted namespaces.
macOS uses Seatbelt. Windows is unsupported. The candidate Python runtime must
contain the original task's scientific dependencies. System-task packages/data
are task-specific and are not all included in this minimal extra.

Every task must declare `dependency_requirements` (use `[]` for standard-library
only tasks). Before agent execution, Diana checks these requirements against the
candidate interpreter's declared package roots, not the controller environment.
Scoring rechecks them and records `dependency_versions`; validation never installs
packages or imports candidate scientific packages into the controller.

From the repository root, after obtaining a clean SkyDiscover checkout:

```sh
REVISION=$(git -C ../skydiscover rev-parse HEAD)
python -m alphacore_cli.evaluation.evox_catalog \
  --repository ../skydiscover --revision "$REVISION" \
  --task circle_packing_square --output benchmark-assets/evox/catalog.json
```

This command checks AST interfaces, declared dependencies, original bytes and
bounded asset paths. It makes no model call and does not execute or edit the
seed/verifier, download assets or overwrite an existing catalog. Paths are
catalog-relative, including ARC support/data/mode bindings. Moving a catalog
requires preserving those relative asset locations.

## Evaluate an already generated program without a model

The helper returns a saved Python source unchanged through a normal Diana Agent,
then runs the normal Runner and scorer. It does not optimize or regenerate it:

```sh
python scripts/evaluate_evox_program.py \
  --catalog benchmark-assets/evox/catalog.json --task-id circle_packing_square \
  --source /absolute/path/submission.py --output results/evox-replay
```

Use `--python /absolute/environment/bin/python` and `--timeout-seconds` to bind
the candidate environment and finite candidate budget. Each invocation uses a
new run ID by default. An explicit run ID must be fresh. `--authority promotion`
labels an independent measurement; it does not perform a promotion decision.
`final_held_out` requires an explicit nonempty catalog binding and must never be
fed back into optimization. A replay is a new measurement, not an overwrite or
exact reproduction of a historical score.

## Use another agent or an external optimization controller

The standard Python API and CLI use the same built-ins, without `--import` of a
Hebe plugin:

```python
import alphadiana as ad

artifacts = ad.runner(
    run_id="evox-measurement-v1", output_dir="results/evox", max_concurrent=1,
).compute(
    agent=ad.agent("YOUR_REGISTERED_HARNESS", version="configured-v1", **agent_config),
    data=ad.dataset(
        "evox_native", catalog="/absolute/catalog.json",
        task_id="circle_packing_square", authority="search",
    ),
    scorer=ad.scorer.create("evox_native", native={"python": candidate_python}),
)
records = artifacts.records()
```

Replace the harness and caller variables deliberately. The agent must put exact
complete Python source in `AgentResponse.answer`; a math-answer extractor that
returns only a scalar is not suitable. Do not assume every existing harness has
that output contract. Fences are not stripped and source is not repaired by the
scorer. Configure the harness to submit source explicitly.

The equivalent YAML benchmark/scorer fragments are:

```yaml
max_concurrent: 1
benchmark:
  name: evox_native
  config:
    catalog: /absolute/catalog.json
    task_id: circle_packing_square
    authority: search
scorer:
  name: evox_native
  config:
    native:
      python: /absolute/environment/bin/python
      timeout_seconds: 600
```

Keep the selected harness's normal `agent` section, then use
`python -m alphacore_cli.evaluation.single_rollout config.yaml` or the normal `run` command.
Native candidate isolation does not remove an independently selected harness's
own runtime requirements (for example, Diana's Podman Pi adapter still needs its
container image). The Hebe Codex/Pi orchestration is not migrated by this task PR.

## Public inputs, valid scores and cleanup

Only public prompt, seed, interface/dependency declarations, helper basenames and
runner-assigned `sample_index`/`execution_id` reach the agent. The two identity
fields keep multi-sample training capture aligned with runner dispatch.
`Benchmark.public_task` removes all other metadata, attachments and gold;
single-rollout task selection preserves that projection. The full original task
remains scorer-side. Native candidate processes receive neither the verifier
files/data nor real credentials/network authority.

Original verifiers execute outside candidate processes; the transport substitutes
data-only RPC, never pickle or candidate imports into the trusted verifier.
Verifier imports temporarily change cwd/import/environment state. Both config
validation and Runner setup therefore require `max_concurrent=1`; the scorer
also serializes its original-verifier region. Scorer teardown closes only its
owned sessions and private runtime resources.

The original finite `combined_score` and feasibility/validity verdict are
preserved. Syntax errors, invalid witnesses and attributable candidate limits can
be measured low/zero outcomes. Broken transport, missing private data, changed
assets/runtime and verifier machinery failures are invalid evaluations, not
rewards. Consumers must require `score_status: valid_scored`; process exit zero
alone is not a score. Memory/scratch checks are reactive, not hard aggregate
quotas; numeric thread environment variables are not CPU-core allocations.

## Migration from Hebe

Source and validation attribution are in the package NOTICE. This PR establishes
the independent Diana owner. Hebe's currently pinned released runtime remains
unchanged until this upstream change is available to consume. Its follow-up must:

1. Update its Diana pin to the accepted upstream commit.
2. Import the benchmark/catalog/runtime from Diana and remove the duplicated
   task/scorer/runtime implementations; keep only optimizer-specific adapters.
3. Preserve public feedback projection, CAS/promotion histories and the private
   evidence boundary, then test the same saved source through the new owner.
4. Use a new run identity for the new runtime schemas. Resume older runs only
   with their frozen original implementation.

The old `evox_problems` plugin is a distinct legacy SkyDiscover execution path;
it is not silently aliased to the native scorer and historical configs are not
reinterpreted. This PR does not migrate unrelated HLE/ALE plugins or optimization
algorithms, merge itself, or replay any completed optimization campaign.
