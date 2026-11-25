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
| `custom` | User-provided task data |
| `gpqa_diamond` | GPQA Diamond |
| `hle` | Humanity's Last Exam |
| `imo_answerbench` | IMO AnswerBench |
| `liberopro` | LIBERO-Pro task cells · robotics extension |
| `mmmu_pro` | MMMU-Pro multimodal tasks |
| `robocasa` | RoboCasa365 target50 tasks · robotics extension |
| `swe_bench` | SWE-bench |
| `terminal_bench2` | TerminalBench 2 |

### Agents

Generic harnesses and dedicated native executors are listed separately from benchmark-specific adapters in the scope column.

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
| `direct_vla` | Native VLA policy executor · robotics extension |
| `swebench_docker` | SWE-bench task-container adapter |
| `terminal_bench2_docker` | TerminalBench 2 baseline adapter |
| `terminal_bench2_openclaw` | TerminalBench 2 OpenClaw adapter |
| `terminal_bench2_opencode` | TerminalBench 2 OpenCode adapter |
| `terminal_bench2_zeroclaw` | TerminalBench 2 ZeroClaw adapter |
| `terminal_bench2_pi_harbor` | Exact local Pi runtime in Harbor-owned TerminalBench 2 trials |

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
| `math_verify` | Mathematical equivalence verification |
| `llm_judge` | Model-based judging |
| `imo_verify` | Required verifier for `imo_answerbench` |
| `swe_bench` | Official SWE-bench evaluation adapter |
| `terminal_bench2` | Verifier reward scorer |
| `native_episode` | Native simulator success · robotics extension |

### Observational metrics

| Key | Scope |
| --- | --- |
| `answer_length` | Post-run final-answer length plus byte, word, and line metadata |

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
