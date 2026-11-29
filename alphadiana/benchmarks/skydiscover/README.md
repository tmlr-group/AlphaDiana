# SkyDiscover task adapters

[EvoX](https://arxiv.org/abs/2602.23413) names a search method described in a
paper. This package integrates task assets and original verifiers from SkyDiscover;
it does not define a standalone EvoX benchmark suite or run that search method.

This package is the canonical implementation. The `evox_native` and
`evox_problems` registry keys retain their historical names. The
[legacy preparation package](../evox/README.md) forwards supported old imports
and commands here. Report the selected task collection, source revision and
evaluation protocol as the benchmark identity.

- `evox_native` evaluates prepared task catalogs with the native verifier path described below.
- `evox_problems` selects tasks from a pinned SkyDiscover checkout. Its
  [benchmark and scorer](problems.py) use the private
  [execution modules](_problems/README.md).

## Prepared catalogs with isolated candidate execution

This package evaluates complete Python programs with pinned original SkyDiscover
verifiers. It does not implement optimization, promotion, artifact
mutation, or the EvoX paper's search budgets. Runtime-sensitive scores include
RPC and platform overhead and are not paper-hardware comparisons.

## Ownership

| Module | Responsibility |
| --- | --- |
| `catalog.py` | Catalog-relative assets, exact provenance validation, Circle Packing preparation CLI. |
| `benchmark.py` | Public prompt and seed, private scorer binding, public-only agent projection. |
| `scorer.py` | Trusted original verifier imports, candidate RPC proxy, score/error attribution. |
| [`frontier_cs.py`](frontier_cs.py) | Load Frontier-CS tasks and call the official algorithmic judge API. |
| [`circle_packing_container.py`](circle_packing_container.py) | Run candidate-only Circle Packing containers with independent trusted geometry scoring. |
| `_codec.py` | Fixed data-only wire types; copied into the untrusted candidate process. |
| `alphadiana.harness.native_program` | Candidate-only isolation, bounded RPC and owned process cleanup. |

Candidate code never runs in the verifier process. The public task has no gold,
private metadata, attachments, catalog paths, evaluator locations or private
labels. The full task remains available only to the trusted scorer/results side.
Only explicitly public prompts, seed bytes, function interfaces, dependency
requirements and helper basenames reach the agent.

Original verifier imports temporarily change process-global Python import state,
working directory and environment. The scorer serializes this region and the
benchmark requires `max_concurrent: 1`; a thread lock alone would not protect
unrelated harness threads from the temporary working directory.

## Catalog API

`load_catalog_task(catalog_path, task_id, authority="search")` supports all prepared
task families without a hardcoded ID list. It resolves paths relative to the
catalog, including helpers, private data, ARC support and authority-specific
bindings. Catalog schema version is `1`, with a nonempty `tasks` list and unique
task IDs. Existing absolute-path prepared catalogs remain supported.

The registered benchmark/scorer key is `evox_native`. Benchmark configuration
accepts exactly one of these forms (never both):

```python
{"catalog": "/absolute/catalog.json", "task_id": "circle_packing_square", "authority": "search"}
{"task": prepared_task_mapping, "authority": "search"}
```

The direct mapping form treats relative paths as relative to the current working
directory; use the catalog form for portable files. Scorer configuration is
`{"native": {"python": "/absolute/environment/bin/python", ...}}`, optionally with
`runtime_identity`. Setup performs the real isolation preflight, freezes its
identity, and rejects any supplied mismatch. Scoring rechecks the identity and all
task digests. Scorer teardown closes its runtime-owned private process registry.

The source checkout must be clean and at the exact 40-character Git commit.
Prompts, seeds, evaluator trees, public helpers and external data have independent
SHA-256 bindings. The Git revision does not cover external prepared datasets.
Catalogs contain private scorer bindings and must not be supplied as agent input.

## Preparation without execution

The preparation helper currently supports only the original Circle Packing
directory. Other prepared task catalogs are accepted by the loader; their data
and interfaces must be prepared separately without reducing original cases.

```sh
python -m alphacore_cli.evaluation.evox_catalog \
  --repository /absolute/clean/SkyDiscover \
  --revision EXACT_40_CHARACTER_COMMIT \
  --task circle_packing_square \
  --output /absolute/new/catalog.json
```

Preparation performs no download, model call, candidate execution or verifier
execution/edit. It checks interfaces with AST, reads original requirements, hashes
assets, rejects symlinks/oversized trees, and exclusively publishes a new catalog
outside the source checkout. It never overwrites existing output.

## ARC-AGI-2 catalogs

Prepare a complete split or repeat `--task` to select exact official task IDs.
Use a clean SkyDiscover checkout and a separate clean ARC-AGI-2 checkout. Pass
the full commit of each checkout and a fresh output directory outside both.

```sh
python -m alphadiana.benchmarks.skydiscover.arc_catalog \
  --repository /absolute/SkyDiscover --revision "$SKYDISCOVER_REVISION" \
  --arc-repository /absolute/ARC-AGI-2 --arc-revision "$ARC_AGI_2_REVISION" \
  --split evaluation --output /absolute/new/arc-evaluation
```

Use the generated `catalog.json` and the original eight-character task ID with
`evox_native`. The catalog records both source revisions and the original ARC
file digest for each task. Preparation uses SkyDiscover's original prompt
formatter and preserves the training pairs and test inputs and outputs. It
does not run models or evaluators.

The search and promotion authorities use the original training objective with
no test solutions mounted. The `final_held_out` authority scores the exact
Python program supplied to it with SkyDiscover's original post-discovery
pass@2 evaluator. Keep the catalog and protected data outside all candidate
workspaces and run that authority after selection. The benchmark's public task
contains the original training prompt and seed program.

## Scoring contract

The agent must return exact complete Python source in `AgentResponse.answer`,
without Markdown fences. The scorer does not extract or repair source. Invalid
Python can be an attributable candidate failure; transport, private-data,
provenance or runtime failures raise `EvoXEvaluationError` (`verifier_error`) and
must not become a measured zero.

Scores come from the original finite `combined_score`. Correctness denotes
original feasibility/validity, not objective optimality. ARC search/promotion use
training pass@2; `final_held_out` uses its separately prepared original private
evaluation binding and is not search feedback.
Every `final_held_out` request requires an explicit, nonempty corresponding mode
binding. Base evaluator fallback is allowed only for search/promotion.

Candidate arguments are call-by-value snapshots: only explicit returned arrays,
tensors, tables and topologies reach verification. PRISM Model references resolve
to unchanged original input objects. The wire codec accepts no pickle, arbitrary
constructor, executable source or import path from candidate output.

This unit was migrated from AlphaHebe commit
`af51334e63cbc09cca8f70ca6516509b0976c89d`. Original evaluator assets are not vendored.
## Supervising an evaluator worker

`EvoXNativeScorer.setup` accepts an optional `control_root` path alongside `native`
and `runtime_identity`. A supervisor that can terminate the scorer worker must
retain this private registry and call
`alphadiana.harness.native_program.cleanup_native_processes(control_root)` in its
own cleanup path. The runtime registers exact process creation identities before
candidate import, including candidates that detach on macOS. The registry path
is not part of the public runtime identity, and candidate processes cannot read it.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
