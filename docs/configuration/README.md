# Configuration

Every AlphaDiana experiment is described by a single YAML file with three required sections (`agent`, `data`, `scorer`), an optional `env` section, and top-level run controls (`run_id`, `max_concurrent`, `num_samples`, `output_dir`, `metadata`). The file is parsed into the `ExperimentConfig` dataclass and launched through the `alphadiana` CLI, where dotted `-o key.path=value` flags can override any field at the command line. This page is the orientation map: see [Config Schema](./config-schema.md) for the core fields and [CLI and Overrides](./cli-and-overrides.md) for command syntax and run-id conventions. `configs/schema.yaml` is an annotated core-shape reference; harness- and benchmark-specific pass-through keys live on their dedicated pages. Release configs are split into `configs/experiments/macro_runs/` for end-to-end benchmarks and `configs/experiments/micro_runs/` for paper-aligned Tool/Skill ablations and the separately labeled Memory extension.

The component names match the Python API. Legacy `benchmark` and `sandbox` sections remain aliases for `data` and `env`. Do not supply both names for one section. Overrides accept either spelling and merge into the same component.

## The four sections

A config has four blocks plus top-level run controls. The following example illustrates composition with provider variables and one AIME task. The README uses `configs/examples/aime2026_opencode.yaml` for OpenCode on three AIME tasks. This shorter DirectLLM example illustrates the same component names:

```yaml
run_id: ""

agent:
  name: direct_llm
  version: "1.0"
  config:
    # Leave blank to reuse exported OPENAI_* provider variables.
    model: ""
    api_base: ""
    api_key: ""
    temperature: 0.6
    max_tokens:

data:
  name: aime
  config:
    dataset: "MathArena/aime_2026"
    split: "train"
    max_tasks: 1

env: null            # null for direct_llm / self-managed OpenCode paths

scorer:
  name: numeric
  config:
    tolerance: 1e-6

max_concurrent: 1
num_samples: 1
output_dir: "./results"
```

| Section | Required | Selects | Notes |
| --- | --- | --- | --- |
| `agent` | yes | the harness | `name` + `version` + open pass-through `config` dict |
| `data` | yes | the task set | `name` + benchmark-specific `config` |
| `env` | optional | the execution environment | `null`, or `{name, config}`; required by paths that use an external sandbox; native owners may manage their own runtime |
| `scorer` | yes | the grader | `name` + scorer-specific `config` |

## Valid names

These are the values the validator and registries accept. Each component owns its `config` block and validates its supported keys. Benchmark, scorer, and environment settings are not harness settings; component hooks may reject unknown keys.

| Block | Accepted `name` values |
| --- | --- |
| `agent.name` | See the complete [agent registry](../architecture/registries.md#agents), including native executors and task adapters |
| `scorer.name` | `numeric`, `math_verify`, `exact_match`, `llm_judge`, `swe_bench`, `terminal_bench2`, `imo_verify`, `native_episode` |
| `env.name` | `null`, `local`, `rock`, `podman`, `swebench_container` |

`env: null` is correct for `direct_llm` and for OpenCode controller modes that self-manage their runtime. ZeroClaw requires a live sandbox or its configured Podman runtime. ROCK-backed runs add a preflight that checks admin/proxy/redis reachability and port ownership before the run starts; non-ROCK runs skip it.

## Top-level run controls

| Key | Default | Meaning |
| --- | --- | --- |
| `run_id` | auto | empty becomes `uuid.uuid4().hex[:12]`; any `/` is replaced with `_` |
| `max_concurrent` | `1` | parallel task executions; validated to the range `1..64` |
| `num_samples` | `1` | attempts per task; independence and eligible aggregate metrics depend on the configured state lifetime |
| `output_dir` | `./results` | where result files and the run report land |
| `task_retries` | `0` | per-task retry budget (must be `>= 0`); the `from_yaml` path defaults to `0` when the key is absent, though the dataclass default is `1` |
| `strict_report`, `strict_isolation` | `false` | stricter reporting / isolation gates |
| `metadata` | `{}` | free-form `author` / `gpu` / `notes` tags |

`ExperimentConfig` lives in `alphadiana/workflows/config/experiment_config.py`; `ConfigValidator` lives at `alphadiana/workflows/config/validator.py`. Result files are written and read through `alphadiana/results/store.py`.

## agent.config: the open pass-through

`agent.config` is a free-form dict. The validator only enforces a small required core (a non-empty `model` for `direct_llm`, a non-empty `api_base` for most agents unless an auto-deploy or podman runtime supplies it); every other key flows straight to the harness. Common LLM fields:

| Key | Default | Notes |
| --- | --- | --- |
| `model` / `model_name` | env | `model` for `direct_llm`/`zeroclaw`, `model_name` for `opencode` |
| `api_base`, `api_key` | env | filled from `OPENAI_BASE_URL` / `OPENAI_API_KEY` when blank |
| `temperature`, `top_p` | harness | DirectLLM/OpenClaw default temperature to `0.7`; ZeroClaw uses `0.0`; omitted `top_p` uses the provider default |
| `max_tokens` / `max_completion_tokens` | none | output length cap |
| `request_timeout` / `timeout` | harness | DirectLLM 600s, OpenClaw 1800s, ZeroClaw 1200s; OpenCode uses `timeout` |
| `stream` / `streaming` | harness | DirectLLM/OpenClaw default on; ZeroClaw CLI is downstream non-streaming; OpenCode is optional |
| `capture_logprobs` | harness-specific | DirectLLM defaults to `true`; other transports require explicit support/configuration |
| `enable_thinking`, `extra_body` | none | reasoning controls; see below |

When the LLM fields are blank, `_apply_agent_env_defaults` fills them from `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL_NAME` (exported in the shell, or loaded by the optional ROCK activation script). Release configs use those environment variables directly or rely on the same defaults. Runtime-backed OpenClaw is the important exception: `OPENAI_BASE_URL` remains the upstream provider endpoint, while the runner resolves and supplies the deployed gateway's lower-case `api_base`.

> [!NOTE] **API-key sentinel:** Agent settings treat `EMPTY` as an environment-fallback sentinel. Required-field validation rejects it only where the selected adapter requires a key. Use `api_key: "sk-EMPTY"` for a keyless local endpoint; hosted providers require valid credentials.

> [!NOTE] **Reasoning is the experimental variable** There is no single canonical reasoning field. `direct_llm` reads `enable_thinking` and `extra_body`; OpenCode configs use `enable_thinking: true`; ZeroClaw uses its provider-specific thinking setting; `runtime_trace_mode: full` controls captured evidence, not model reasoning. Do not push reasoning controls through CLI overrides on contract runs; treat reasoning effort as the variable under study, not plumbing.

## Environment-variable expansion

Strings are expanded in two phases at load time. First, `os.path.expandvars` resolves `$VAR` and `${VAR}` in every string (so `${SANDBOX_ID}`, `${ROCK_BASE_URL}`, `${OPENAI_BASE_URL}` come from the shell). After the CLI overrides are merged, any string that is *wholly* an unresolved `${VAR}` is blanked to `""`, so a missing variable degrades to empty rather than leaking a literal placeholder.

## Running and overriding

```bash
alphadiana compute config.yaml
alphadiana compute config.yaml -o agent.config.temperature=0.5 -o max_concurrent=4
alphadiana compute config.yaml -o run_id=fresh_run_id  # use a new ID for fresh execution
alphadiana validate config.yaml
read -r -p 'Completed run ID: ' run_id
alphadiana analyzer "results/${run_id:?enter the run ID}.jsonl" --output-dir "figures/$run_id"
alphadiana batch a.yaml b.yaml --parallel
alphadiana env                            # ROCK service + port health
```

`-o` (long form `--override`) is repeatable and takes a dotted `key.path=value`. Values are coerced automatically in order `bool -> int -> float -> str`, so `-o num_samples=4` becomes an int and `-o agent.config.stream=false` becomes a bool. There is no quoting escape, so a string-valued field that looks numeric will be coerced. Normal resume is scorer-aware and reuses eligible saved task/sample results. Recovery refuses unresolved attempt admissions; in-place `--redo-all` is rejected when tracked attempts already exist. Use a new `run_id` for fresh execution. Cross-task partial runs and partially sampled cross-sample tasks cannot reconstruct their native state and must start fresh. See [CLI and Overrides](./cli-and-overrides.md) for the full command and run-id reference.

## Editing configs safely

Edit YAML with `sed` or by hand, not by round-tripping through `yaml.safe_dump`: the dumper drops comments and block scalars and produces large spurious diffs. Downscaled or variant runs must use a distinct `run_id` suffix rather than CLI overrides of contract parameters.

## A note on the configs/ tree

Ordinary experiment YAML uses `ExperimentConfig` and runs with `alphadiana compute`.
The [configuration entry-point map](../../configs/README.md) distinguishes agent-only
preparation, versioned `defaults`/`variants` campaigns, SWE-agent rollout manifests,
and frozen serving-workload JSON. Select the matching parser rather than passing
every file through experiment validation.

## Reading and maintaining this section

- Use the schema and configuration model as the executable authority for fields, defaults, and supported combinations.
- Keep campaign manifests and serving-workload protocols distinct from ordinary ExperimentConfig YAML.

Parent guide: [AlphaDiana documentation](../README.md).
