# Evaluation axes: Tools, Skills, and Memory

AlphaDiana can compare matched harness conditions that change tool exposure,
skill loading, or memory behavior. These are useful controlled comparisons, but
they are not always literal one-variable interventions: disabling tools can also
replace prompt text, and enabling a skill or memory mode can add instructions as
well as runtime state.
There are three axes:

- **Tool** — whether the harness exposes its native tools (file, bash, sandbox).
- **Skill** — whether a skill bundle is loaded into the harness.
- **Memory** — whether the harness keeps a persistent memory store, and at what
  scope.

## Published study coverage

The paper studies tools, skills, and memory in
[Section 4 and Appendix D](https://arxiv.org/pdf/2610.20675v1#page=8).

| Axis | Published comparisons | Source |
| --- | --- | --- |
| Tool | ZeroClaw and OpenCode; Qwen3.5-27B and Kimi-K2.6; GPQA-Diamond and AIME 26; default versus tool-registry removal | Figure 10, Appendix D.2 |
| Skill | The same model/harness/task combinations; default versus Math or General libraries | Figures 11–12, Appendix D.3 |
| Memory | OpenClaw, OpenCode, and ZeroClaw; Qwen3.5-27B on AIME 26; three persistence scopes | Figures 13–14, Appendix D.4 |

OpenClaw participates in the memory study. The tool/skill matrix uses ZeroClaw
and OpenCode. Each comparison includes its prompt and runtime settings.

## Release presets

The release provides the following configuration matrices:

| Axis | Coverage |
| --- | --- |
| Tool | Complete Table 2 config matrix: 8 Full + 8 Minimal conditions |
| Skill | Complete Table 3 skill config matrix: 8 Math + 8 General conditions; shares the 8 Full baselines |
| Memory | Complete 9-cell AIME/Qwen runtime scope reference matrix |

Runtime scope names and paper conditions are mapped below. Reproduction also
requires the paper's task order, reset policy, prompts, and retained artifacts.

For a matched comparison, keep the model, sampling parameters, benchmark,
scorer, and unrelated harness settings fixed, then document the complete
condition bundle that changed. Treat the score delta as an association with that
bundle, not as an isolated causal contribution from a single capability.

A useful reference point is the **Direct LLM** baseline (`direct_llm` harness),
the model without an agent scaffold. A harnessed cell below a matched DirectLLM
cell may be described as an *agent scaffold tax*, provided both cells use the
same model and evaluation protocol. Report score deltas from the run's result
store and task-level artifacts. See [Harnesses](../harnesses/) for the
four harnesses themselves.

## What "off" means per axis

"Off" is defined per axis and the definitions are not interchangeable.

| Axis | "On" | "Off" |
|---|---|---|
| Tool | Harness exposes its native tools and uses the corresponding prompt condition | Tools are filtered and the system/user prompt condition may also be rewritten |
| Skill | A skill bundle is mounted and named in the prompt | No skill bundle is loaded and the skill-introduction prompt is absent |
| Memory | Retain designated memory and add memory-use instructions | Clear memory between attempts without explicitly eliciting its use |

Note that **Tool-off** and **Memory-off** are not the same configuration.
Tool-off strips every tool and rewrites the system prompt — it is the floor on
what the harness can do. Memory-off keeps the harness's native tools and is the
reference condition for the published memory comparison. Native memory
availability is distinct from whether its use is elicited or its state persists.

For the paper-aligned runnable matrix, see
[`configs/experiments/micro_runs/`](../../configs/experiments/micro_runs/README.md). For Skill mechanics
(bundles mounted via `agent.config.skill_folder`), see the
[Harnesses overview](../harnesses/).

## Published memory conditions

Figures 13–14 and Appendix D.4 keep Qwen3.5-27B weights fixed and evaluate
memory on AIME 26. Raw interaction histories and workspace files reset between
attempts; designated memory persists according to the condition.

| Paper condition | State boundary |
| --- | --- |
| Cross-Rollout | Four attempts on one problem share writable memory; clear it before the next problem |
| Cross-Task | Four separate runs process Tasks 1–30 sequentially; each starts with empty memory and retains it across tasks |
| Cross-Dataset | Build memory on AIME 25, freeze it before AIME 26, and read it without updates on target tasks |

In Figure 13, the three conditions improve OpenCode and reduce OpenClaw and
ZeroClaw accuracy relative to Default Harness; all nine remain below Direct.
Figure 14 reports accuracy as memory accumulates across tasks or rollouts.

The interventions change both memory instructions and persistence. Retrieval,
prompt length, and control loops also differ across harnesses, so the measured
differences describe complete configurations. Cross-Rollout attempts can reuse
earlier solutions; Cross-Task running accuracy also depends on task difficulty.

## Runtime memory controls

The release reference matrix implements three persistence scopes across
OpenClaw, OpenCode, and ZeroClaw.

| Scope | What persists | n | Boundary |
|---|---|---|---|
| Intra-Task | Native memory is enabled only inside one solve | one work item | Fresh state for every `(task, sample)` |
| Cross-Sample | Memory accumulates across samples of the same problem | multiple | Runner recreates the harness and sandbox when the task ID changes |
| Cross-Task | Memory accumulates across different problems | configurable | Harness and sandbox remain live for the sequential run |

`cross_sample` supplies the persistence boundary used by Cross-Rollout;
`cross_task` supplies the boundary used by Cross-Task. Each paper condition also
requires its task order, prompts, and reset policy. `intra_task` resets state for
each attempt. Cross-Dataset additionally requires building and freezing memory
on the designated source dataset before target evaluation.

### Harness-native storage and retrieval

The runner controls reuse boundaries; each harness implements its native
storage and retrieval. Inspect solve/store traces and memory artifacts to
establish what a run retained or retrieved.

| Harness | Backend | Mechanism |
|---|---|---|
| [OpenCode](../harnesses/opencode.md) | OpenCode session chain + per-task `/compact`; persistent HOME (`opencode.db` sqlite) bind-mounted at `{workdir}/.controller-home` | Session history and compaction summaries carry information from earlier solves |
| [OpenClaw](../harnesses/openclaw.md) | `memory-lancedb` vector plugin, backed by an OpenAI-compatible embedding endpoint (for example a local vLLM serving an embedding model) | One distilled `[fact]` sentence per problem via a forced store-turn; recall injected under a `<relevant-memories>` "untrusted historical data" guard |
| [ZeroClaw](../harnesses/zeroclaw.md) | sqlite + vector (embeddings via an OpenAI-compatible endpoint), `memory_store` / `memory_search` | Stores and retrieves text through native memory tools; solve/store traces identify the retained and recalled items |

### Configuration

Memory is enabled per harness through `agent.config`. The master switch is the
same across all three harnesses; the remaining keys are harness-specific.

| Key | Harness | Purpose |
|---|---|---|
| `memory_scope` | all three | `intra_task`, `cross_sample`, or `cross_task`; stateful scopes are sequential |
| `persistent_memory` | all three | Retain native memory across work items |
| `memory_enabled` | all three | Enable native memory even when the store is isolated to one work item |
| `strict_memory` | all three | Require verifiable native memory execution; no silent fallback |
| `compact_after_task` | OpenCode | Run `/compact` after each task |
| `fresh_session` | OpenCode | Fresh session per task; fills and injects the harness memory bank instead of chaining sessions |
| `memory_freeze` | OpenCode | Transfer mode: frozen tasks fork from a post-build HOME snapshot |
| `oracle_feedback` | all three | Post-solve reflection turn that reveals `ground_truth` (oracle-feedback v2) |
| `context_limit` / `output_limit` | OpenCode | Declare token budget so OpenCode's native autocompact fires before the provider's hard wall |
| `memory_embedding.{base_url, model, dimensions, search_mode}` | ZeroClaw | Vector recall; omit `base_url` to fall back to FTS-only |
| `memory_lancedb.{api_key, model, base_url, dimensions, db_path, auto_capture, auto_recall}` | OpenClaw | Flat keys in one dict: embedding endpoint (api_key, model, base_url, dimensions) and the LanceDB store path. `auto_capture` / `auto_recall` are read on the gateway path only; the local-agent path hardcodes `autoCapture: false` and `autoRecall: true` |

OpenCode's flags are parsed by `OpenCodeAgent.setup()` in
`alphadiana/harness/opencode/agent.py`. ZeroClaw's memory store-turn is
`_memory_store_via_agent` in `alphadiana/harness/zeroclaw/agent.py`, which skips the write when a task
carries `metadata['memory_mode'] == 'frozen'`. OpenClaw runs memory through an
embedded `openclaw agent --local` two-turn flow
(`alphadiana/harness/openclaw/agent.py`) so the `memory-lancedb` plugin's
`autoRecall` / `autoCapture` hooks fire; the chat/completions path never
triggers them.

The separate transfer protocol is data-driven: each task carries `metadata.memory_mode`, either
`build` (write + recall) or `frozen` (recall only). The default is `build`.

### Running a memory experiment

```bash
python -m alphacore_cli.evaluation.commands run \
  configs/experiments/micro_runs/Memory/cross_task/aime2026_zeroclaw_qwen35_27b.yaml \
  --redo-all
```

The ZeroClaw Cross-Task reference uses sqlite FTS mode (no embedding endpoint
needed). It reads provider and ROCK environment variables including `OPENAI_MODEL_NAME`,
`OPENAI_BASE_URL`, `OPENAI_API_KEY`, `ROCK_BASE_URL`, and `ROCK_PROXY_URL`. An
unset one is blanked rather than reported. The three `OPENAI_*` are named back to
you when the run dies, but an unset `ROCK_*` fails opaquely: the runner quietly
falls back to a default localhost ROCK port and you get a connection error.

The config also pins `rock_image: zeroclaw-reasoning:0.6.9`, which makes the
runner auto-create a ROCK sandbox, so the ROCK mode prerequisites on the
[ZeroClaw](../harnesses/zeroclaw.md) page apply first: build that image locally (it
is not published on Docker Hub), then start the host ROCK services with
`bash install/setup/start_zeroclaw.sh` and export their URLs with
`source scripts/rock_env.sh`. Both scripts need the `ref/ROCK` checkout that the
one-time setup in [Installation](../getting-started/installation.md) creates, and
abort without it, which is what leaves the two `ROCK_*` variables unset.

Cross-Sample is not just `num_samples > 1`: `memory_scope: cross_sample` also
enforces sequential dispatch and explicitly rebuilds harness/sandbox state at
the task boundary. With `strict_memory: true`, ZeroClaw verifies that the native
entry count increased and OpenClaw verifies a new LanceDB transaction before a
work item is accepted.

Cross-Sample and Cross-Task samples are deliberately dependent observations.
The generated report therefore labels their aggregates `Sequential Any@k` and
`Sequential Mean@k`; they must not be interpreted as standard independent
pass@k estimates.

### Reading the results

Memory results land through the result store at
`alphadiana/results/store.py`; the run loop lives under
`alphadiana/workflows/` (`alphadiana/workflows/runner.py`). The plots and the scope
ladder are regenerated from the recorded results.

Report the configured sample count, run IDs, and uncertainty with every result.
Do not infer precision or robustness from an intended design when the matching
artifacts are not present in the checkout.
