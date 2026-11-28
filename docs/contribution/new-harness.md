# Adding a Harness

A harness in AlphaDiana is an **Agent**: a class that turns a benchmark task into
an answer (and a trajectory of how it got there). The baseline
[`direct_llm`](../harnesses/direct-llm.md) is a single chat call; the agentic
harnesses [`opencode`](../harnesses/opencode.md),
[`openclaw`](../harnesses/openclaw.md), and [`zeroclaw`](../harnesses/zeroclaw.md)
drive an external CLI or gateway through their configured runtime. They all implement the same small
interface, so adding a new one is a matter of subclassing `Agent`, returning an
`AgentResponse`, and registering the class.

## 1. Subclass `Agent`

The base class lives at `alphadiana/harness/base.py`. It is an `ABC` with two
abstract methods and one optional hook:

```python
from typing import Any, Optional

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse


class MyAgent(Agent):
    name = "myagent"      # registry key, used as agent.name in config
    version = ""          # set by the runner from config.agent_version

    def setup(self, config: dict) -> None:
        # Read agent.config here; store endpoint, model, timeouts, etc.
        ...

    def solve(self, task: BenchmarkTask, sandbox: Optional[Any] = None) -> AgentResponse:
        # Do the work; return an AgentResponse.
        ...

    def teardown(self) -> None:
        # Optional; default is a no-op. Clean up containers/processes here.
        ...
```

Set the two class attributes `name: str` and `version: str`. The `name` is the
registry key that a config selects via `agent.name`. The runner instantiates the
class, assigns `agent.version` from the config, then calls `setup()` once per
instance and `solve()` per work item. Cross-sample memory replaces the instance
at task boundaries; see [Runner lifecycle](../architecture/engine-and-runner.md).

### `setup(config)`

`config` is the `agent.config` block from the YAML. Read every key you need here
and stash it on `self`. By convention, treat the literal API key `EMPTY`
(case-insensitive) as *unset* and fall back to the environment, and use
`sk-EMPTY` in configs for keyless local vLLM. Required-field validation rejects
missing values only where the selected adapter requires that field. The shared logprob helper `resolve_logprob_capture_config(config)`
(`alphadiana/harness/proxies/logprob_capture.py`) gives you a consistent
`{enabled, top_logprobs}` if you want observability parity with the other
harnesses.

### `solve(task, sandbox)`

`task` is the benchmark's solver-facing `public_task(task)` projection. It may
omit `ground_truth` and grader-private metadata. Do not depend on private
scoring bindings; Runner retains the original task for scoring and persistence.
`sandbox` is provided when the config sets a
`sandbox.name`; the baseline path leaves it `None`. Do the actual solving and
return an `AgentResponse`.

## 2. Return an `AgentResponse`

`AgentResponse` is a `@dataclass` in `alphadiana/harness/base.py`. General answer
scorers grade `answer`, but benchmark-specific scorers may also consume response
metadata or artifacts. Check every target scorer before defining the contract.

| Field | Type | Purpose |
|---|---|---|
| `answer` | `Any` | Extracted answer used by general answer scorers. `None` marks a failed/timed-out attempt. |
| `trajectory` | `list[dict]` | Per-step record of the run. |
| `raw_output` | `str` | Full model/CLI output. |
| `token_usage` | `dict` | Prompt/completion token counts. |
| `token_entropy_stats` | `dict` | Logprob-derived entropy (from the logprob helper). |
| `wall_time_sec` | `float` | End-to-end latency. |
| `metadata` | `dict` | Free-form. Failure reasons, transport, status flags. |

The dataclass also carries extended observability fields absorbed from `codex-dev`
(all optional, default-empty): `reasoning_trajectory`, `request_messages`,
`response_json`, `sandbox_id`, `gateway_url`, `artifact_manifest`,
`gateway_log_excerpt`, `workspace_snapshot_paths`, `workspace_file_contents`,
`sandbox_metadata`, `system_prompt`, and `finish_reason`. Populate whatever your
harness can produce; they make a run auditable, and scorer-specific fields can
affect scoring.
Set `answer = None` and record a reason in `metadata` (for example
`failure_reason`) when a run cannot produce a gradable answer.

## 3. Register the class

The registry is `AgentRegistry` in `alphadiana/harness/registry.py`, a
classmethod-only singleton over a class-level `_registry: dict[str, Type[Agent]]`.

| Method | Behavior |
|---|---|
| `AgentRegistry.register(name, cls)` | Add `cls` under string key `name`. |
| `AgentRegistry.get(name)` | Return the class; raises `KeyError` listing available names if missing. |
| `AgentRegistry.list()` | Sorted list of registered names. |

Register **at the bottom of your agent module** so the call fires on import. A
`register_agent(name)` is also available. Core reasoning harnesses commonly
register directly; native executors such as SWE-Agent use the decorator.
A direct registration looks like this:

```python
# Example module: alphadiana/harness/<your_agent>/agent.py
AgentRegistry.register("myagent", MyAgent)
```

## 4. Add the built-in registration import

Registration is **import-triggered, not auto-discovered**. The module-level
`register()` call runs when the module is imported.
`load_builtin_agents()` in `alphadiana/workflows/setup/components.py` imports each
built-in agent module. Runner setup calls this loader through
`register_builtin_components()`. Add your module to that list:

```python
# alphadiana/workflows/setup/components.py, in load_builtin_agents()
import alphadiana.harness.direct_llm.agent        # noqa: F401
import alphadiana.harness.openclaw.agent    # noqa: F401
import alphadiana.harness.opencode.agent    # noqa: F401
import alphadiana.harness.zeroclaw.agent    # noqa: F401
import alphadiana.harness.myagent.agent     # noqa: F401  # <- add this
```

The same import-for-side-effect pattern registers benchmarks, sandboxes, and
scorers. **Forgetting the import line is the most common mistake** — the agent
looks registered (the `register()` call is in the file) but `AgentRegistry.get`
never sees it, so `agent.name: myagent` fails with a `KeyError` listing the names
that *were* imported.

## 5. Select it from a config

Once registered and imported, a config selects the agent by its `name`:

```yaml
agent:
  name: myagent
  version: "1.0"
  config:
    model: Qwen/Qwen3.5-27B
    api_base: http://127.0.0.1:8011/v1
    api_key: sk-EMPTY
```

Validate, then run:

```bash
read -r -p 'Harness config path: ' config
python -m alphacore_cli.evaluation.commands validate "${config:?enter the config path}"
python -m alphacore_cli.evaluation.commands run "$config"
```

Consumers that supervise Diana's existing Pi or DeepSeek runtimes should use
the versioned [native harness API](../architecture/native-harness-api.md),
instead of importing their private configuration or cleanup implementations.

## Optional: skills

If your harness should expose AlphaDiana skill bundles to the model, read the
`agent.config.skill_folder` key in `setup()` and mount the bundle into the
sandbox. Use `alphadiana.harness.base.resolve_runtime_skill_folder` to resolve it.
An empty value disables it; an absolute
path is used as-is; a value with `/` resolves against the cwd; a bare name
resolves to `alphadiana/harness/skills/<name>/` (for example `advanced-maths`).
Skills are **not** auto-injected into context, so your system prompt must instruct
the model to read the mounted `SKILL.md`.
