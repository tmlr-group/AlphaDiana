# Registries

AlphaDiana has five class registries: benchmarks, agents, sandboxes, scorers,
and observational metrics. Configuration selects a key; the centralized
`workflows/setup/components.py` imports built-in modules, then `Runner.setup()` resolves each
key, instantiates the class, and calls `setup()`.

Built-ins register through explicit imports. The installed [Bio extension](../../extensions/bio/README.md)
and [robotics extension](../../extensions/robotics/README.md) keep their own
registration modules and use the same registries.

## Available components

Use `alphadiana list-benchmarks` for the full list in the active installation.
The tables below show representative providers. The benchmark catalog links
the [full guide index](../benchmarks/README.md) and the matching companions.
The [Bio registration module](../../extensions/bio/src/alphadiana_bio/registration.py)
and [robotics registration module](../../extensions/robotics/src/alphadiana_robotics/registration.py)
list the imports each companion enables.

### Benchmarks

| Key | Purpose |
| --- | --- |
| `aime` | AIME math tasks |
| `ale_bench` | Official ALE-Bench heuristic optimization (Docker & Apple Silicon native) |
| `custom` | User-provided task data |
| `evox_native` | Prepared SkyDiscover task-catalog adapter; historical EvoX key |
| `evox_problems` | Selected SkyDiscover task-directory adapter; historical EvoX key |
| `flashinfer_bench` | FlashInfer GPU kernel definitions and workloads |
| `frontier_cs` | SkyDiscover Frontier-CS C++ algorithmic tasks |
| `gears_perturb` | Norman (2019) K562 Perturb-seq verified replay · Bio extension |
| `gpqa_diamond` | GPQA Diamond |
| `hle` | Humanity's Last Exam |
| `hle_verified` | HLE-Verified with hybrid exact + semantic judging |
| `imo_answerbench` | IMO AnswerBench |
| `libero` | LIBERO task streams · robotics extension |
| `liberopro` | LIBERO-Pro 16-cell tasks · robotics extension |
| `math_optimization` | Non-obtuse Mesh Repair and 1000-robot Warehouse MAPF packs |
| `mmmu_pro` | MMMU-Pro multimodal tasks |
| `perturbhd` | Protected perturbation discovery (Recall@Budget / Recall@FDR) · Bio extension |
| `prepared` | Canonical prepared text datasets with private grader bindings |
| `review_cases` | Immutable regression cases frozen from Review Workspace |
| `robocasa` | RoboCasa365 target50 tasks · robotics extension |
| `robodojo` | RoboDojo evaluation streams · robotics extension |
| `sky_harbor` | Adapter for externally supplied Harbor-format single-file tasks; no fixed task collection |
| `skysynth_kvstore` | Frozen SkySynth C++ KVStore contract tasks |
| `swe_bench` | SWE-bench Verified and Verified Mini |
| `terminal_bench2` | TerminalBench 2 |

### Agents

Generic harnesses and dedicated native executors are listed separately from benchmark-specific and extension adapters in the scope column.

| Key | Scope |
| --- | --- |
| `direct_llm` | Generic direct provider baseline |
| `openclaw` | Generic OpenClaw gateway and local-memory harness |
| `opencode` | Generic OpenCode CLI harness |
| `zeroclaw` | Generic ZeroClaw CLI harness |
| `pi` | Generic Pi agent in a rootless Podman runtime |
| `deepseek_harness` | Generic DeepSeek native harness in rootless Podman |
| `sweagent` | Native SWE-Agent executor for SWE tasks |
| `terminus2` | Native Terminus2 executor in Harbor-owned TB2 trials |
| `apollo` | Cross-system AlphaApollo subject adapter (`EXECUTION_API_VERSION == 1`) |
| `studio_llm` | Frozen Studio asset consumer over Core generation |
| `swebench_docker` | SWE-bench task-container adapter |
| `terminal_bench2_docker` | TerminalBench 2 baseline adapter |
| `terminal_bench2_openclaw` | TerminalBench 2 OpenClaw adapter |
| `terminal_bench2_opencode` | TerminalBench 2 OpenCode adapter |
| `terminal_bench2_zeroclaw` | TerminalBench 2 ZeroClaw adapter |
| `terminal_bench2_pi_harbor` | Exact local Pi runtime in Harbor-owned TerminalBench 2 trials |
| `direct_bio` | Direct/offline Bio candidate-score methods · Bio extension |
| `gears` | Verified-replay GEARS adapter · Bio extension |
| `direct_vla` | Native VLA policy executor · robotics extension |
| `apollo_robotics` | Manifest-bound Apollo robot planner execution · robotics extension |
| `apollo_robot_pi` | Pi driving a served Apollo robot episode via MCP tools · robotics extension |
| `apollo_direct_vla` | Planner-free RoboDojo Direct VLA execution · robotics extension |
| `apollo_robotics_replay` | Diagnostic model-free RoboDojo trace replay · robotics extension |

### Sandboxes

| Key | Scope |
| --- | --- |
| `local` | Restricted local execution; not a general substitute for shell-heavy harness commands |
| `podman` | Rootless Podman session |
| `rock` | Remote/container sandbox through ROCK |
| `swebench_container` | Task-bound SWE-bench container |

### Scorers

| Key | Scope |
| --- | --- |
| `exact_match` | Normalized exact comparison |
| `numeric` | Numeric answer comparison |
| `integer_answer` | Exact whole-number comparison (`apollo.integer_answer.v1`, no float tolerance) |
| `math_verify` | Mathematical equivalence verification |
| `llm_judge` | Model-based judging |
| `prepared_answer` | Private versioned grader dispatch for `prepared` datasets |
| `imo_verify` | Required verifier for `imo_answerbench` |
| `hle_verified` | Deterministic MCQ + protected LLM semantic verifier for `hle_verified` |
| `swe_bench` | Official SWE-bench evaluation adapter |
| `terminal_bench2` | Verifier reward scorer |
| `ale_bench` | Official ALE-Bench Docker or native judge |
| `frontier_cs` | Official Frontier-CS C++ judge API |
| `flashinfer_bench` | Serial FlashInfer kernel verifier |
| `evox_native` | Original SkyDiscover verifier for prepared catalogs |
| `evox_problems` | Pinned SkyDiscover task verifier |
| `math_optimization` | Raw metric feedback and completion scorer for Mesh/MAPF packs |
| `sky_harbor` | Podman `tests/test.sh` reward verifier for `sky_harbor` |
| `skysynth_kvstore` | Original selected C++ test verifier for `skysynth_kvstore` |
| `gears_perturb` | Perturb-seq expression-profile scorer · Bio extension |
| `perturbhd` | Continuous Recall@Budget / Recall@FDR scorer (fixture or protected TEST-once) · Bio extension |
| `native_episode` | Native simulator success · robotics extension |
| `apollo_robotics_episode` | Verified Apollo native robot episode scorer · robotics extension |
| `apollo_direct_vla_episode` | Verified Apollo Direct VLA episode scorer · robotics extension |
| `apollo_robotics_replay_episode` | Verified Apollo trace-replay episode scorer · robotics extension |

### Observational metrics

| Key | Scope |
| --- | --- |
| `answer_length` | Post-run final-answer length plus byte, word, and line metadata |
| `profile_delta_pearson` | Top-20 DE delta Pearson correlation (`p_delta_top20`) · Bio extension |
| `profile_all_gene_pearson` | Contrast-only all-gene Pearson correlation · Bio extension |
| `profile_mae` | Macro-perturbation all-gene mean absolute error · Bio extension |
| `profile_pds` | Perturbation Discrimination Score (L1 retrieval rank in `[0, 1]`) · Bio extension |
| `profile_des` | Differential Expression Score F1 (deferred for mean-only tracks) · Bio extension |
| `profile_delta_mean` | Percent improvement over `cell_mean` or `train_mean` baseline · Bio extension |

Per-task observation contracts and the built-in answer-length implementation
live together in `alphadiana.measurement.observations`. Batch analysis over saved
runs lives in `alphadiana.analysis.measurements`.

Metric plugins implement `EvaluationMetric`, register through
`MetricRegistry`, and are configured in the top-level `metrics` list. They run
after the scorer and cannot replace `ScoreResult`.

## Registration forms

Agents and many benchmarks call their registry directly:

```python
AgentRegistry.register("my_agent", MyAgent)
```

Sandboxes and scorers commonly use decorators:

```python
@register_sandbox("my_sandbox")
class MySandbox(Sandbox):
    ...

@register_scorer("my_scorer")
class MyScorer(Scorer):
    ...
```

Both forms mutate a process-local registry. Registering an existing name replaces
its implementation within that family. Benchmark, agent, sandbox, scorer and
metric names remain independent.

## Adding a component

1. Implement the appropriate base class.
2. Register a stable, lowercase config key in that module.
3. Add the import to the owning registration module. Built-ins compose in `workflows/setup/components.py`.
4. Put adapter checks in `validate_experiment_config()`. A benchmark can own pairing in
   `validate_component_selection()` and saved-result admission in `validate_resume()`.
5. Add focused registry/setup tests and one real smoke before claiming runtime support.
6. Document the new key in the relevant inventory and runbook.

Keeping the import list explicit makes supported built-ins reviewable, but it also means a class can exist in the repository without being selectable until the import is added.

## Related pages

- [Engine & Runner](./engine-and-runner.md)
- [Sandboxes & Isolation](./sandboxes.md)
- [Scoring & Results](./scoring-and-results.md)
- [Harnesses Overview](../harnesses/)
