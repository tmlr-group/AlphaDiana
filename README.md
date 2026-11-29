<h1 align="center">
  <img src="docs/assets/alphadiana-logo.png" alt="AlphaDiana" width="128"><br>
  <b>AlphaDiana: A Measurement System for Agents <br> in Verifiable Reasoning Tasks</b>
</h1>

<p align="center">
  <a href="https://alphadiana.org/"><img src="https://img.shields.io/badge/Project%20Website-AlphaDiana-1f6feb"></a>
  <a href="https://arxiv.org/abs/2610.20675"><img src="https://img.shields.io/badge/arXiv-2610.20675-b31b1b"></a>
  <a href="docs/README.md"><img src="https://img.shields.io/badge/Docs-AlphaDiana-105864"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-2da44e"></a>
</p>

<p align="center">
  English | <a href="README_zh.md">中文</a>
</p>

Compare scores, resource use, and execution traces across models and harnesses on verifiable tasks. More experiments and analysis of agent behavior, components, and efficiency can be found in the [**Paper**](https://arxiv.org/abs/2610.20675).

AlphaDiana runs agents on benchmarks, scores answers under explicit contracts, and saves full execution evidence for offline analysis and rescoring.

[**Positioning**](#positioning) | [**Why AlphaDiana**](#why-alphadiana) | [**Scope**](#scope-at-a-glance) | [**Quick Start**](#quick-start) | [**Docs & Architecture**](#documentation) | [**Ecosystem**](#ecosystem) | [**Citation**](#citation-and-acknowledgement)

## Positioning

A **harness** controls how a model uses prompts, tools, skills, and persistent state. Changing the harness can change model behavior; AlphaDiana links authoritative scores directly to execution evidence.

![Position of AlphaDiana](docs/assets/alphadiana-motivation.png)

*A model, its harness, and its execution settings jointly shape agent behavior across macro (trajectory) and micro (component) evaluations.*

## Why AlphaDiana?

- **Compare agents:** evaluate model–harness pairs on matched tasks, sampling budgets, and isolation settings.
- **Inspect failures:** trace wrong answers through `score_status`, tool interactions, post-tool entropy, and saved action patterns.
- **Test components:** ablate tools, skills, or memory and compare outcomes under recorded budgets.
- **Reopen & rescore offline:** re-analyze or rescore saved JSONL evidence (including container verifier snapshots) without re-running the solver.

![AlphaDiana execution and measurement overview](docs/assets/alphadiana-overview.png)

*Execution produces canonical traces and artifacts. Paper examples show benchmark scores, failure-label incidence, output-token usage, and tool-removal effects.*

## Scope at a glance

Follow setup, execution, measurement, and extension in the table below; links lead to full catalogs and runtime guides.

| Layer | Dimension | Coverage |
|---|---|---|
| **CONFIGURE** | [Harnesses](docs/harnesses/README.md) | DirectLLM, OpenCode, OpenClaw, ZeroClaw, Pi, DeepSeek, SWE-Agent, Terminus2, AlphaApollo, Bio & Robotics |
| | [Components](docs/concepts/evaluation-axes.md) | **Tools** (full / filtered) · **Skills** (math / general) · **Memory** (intra / cross-sample / cross-task) |
| | [Environments](docs/architecture/sandboxes.md) | Local, rootless Podman, Docker, ROCK, Harbor · any OpenAI-compatible model endpoint |
| **RUN** | [Benchmarks](docs/benchmarks/README.md) | **Task suites and adapters:** Math & QA (AIME, GPQA, HLE, IMO, MMMU-Pro) · SWE & Systems (SWE-bench, TB2, Harbor adapter, KVStore)<br>Algorithms & Kernels (ALE-Bench, Frontier-CS, FlashInfer, SkyDiscover adapters, Math Opt) · [Bio](extensions/bio/README.md) & [Robotics](extensions/robotics/README.md) |
| | [Execution](docs/configuration/README.md) | CLI / YAML, Python API, [Dashboard](docs/workspaces/dashboard.md) · sampling, budgets, concurrency, resume |
| **MEASURE** | [Scoring](docs/architecture/scoring-and-results.md) | Exact, numeric, symbolic, LLM judge, official verifiers, continuous metrics (`score_status` validity) |
| | [Analysis](docs/analysis/saved-run-analysis.md#built-in-measurements) | Accuracy, Pass@k, Avg@k, tokens, time, post-tool entropy, LLM action/failure labels, offline `rescore()` |
| **EXTEND** | [Plugins](docs/architecture/registries.md) | Benchmarks, Harnesses, Sandboxes, Scorers, Observational & Reference-Free Metrics, Companion Wheels |

<details>
<summary>Runtime notes &amp; discovery</summary>

- Run `alphadiana list-benchmarks` to list all suites active in your current installation (including installed Bio/Robotics companions).
- Always check `score_status` and planned vs. valid sample counts when comparing runs; match scorers, isolation, and budgets.
- Post-tool entropy requires captured probabilities with tool-feedback attribution; action/failure annotations require an explicitly enabled analysis model (`--judge` / `judge=True`).

</details>

## Quick Start

### 1. Install

AlphaDiana **0.2.4** builds on [**AlphaCore**](https://github.com/tmlr-group/AlphaCore) (`>=0.1.4,<0.2`) and its evaluation CLI (`alphacore-cli[evaluation]>=0.2.0,<0.3`). Because first-party packages are installed from GitHub rather than public PyPI (the unrelated PyPI `alphacore` package does not satisfy this dependency), install `alphacore` and `alphacore-cli[evaluation]` from GitHub before installing AlphaDiana in a clean Python 3.12 Conda environment:

```bash
conda create -n alphadiana python=3.12 -y
conda activate alphadiana
python -m pip install --upgrade pip

# Install AlphaCore and its evaluation CLI from GitHub first
python -m pip install \
  "alphacore @ git+https://github.com/tmlr-group/AlphaCore.git" \
  "alphacore-cli[evaluation] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/cli"

# Install AlphaDiana (CLI, analysis/figure exports, benchmarks, and agents)
git clone https://github.com/tmlr-group/AlphaDiana.git
cd AlphaDiana
python -m pip install -e ".[cli,analysis,benchmarks,agents]"
python -m pip check
```

See the [Installation Guide](docs/getting-started/installation.md#install-the-package) for additional profiles (`dashboard`, `workspace`, `bio`, `robotics`, `apollo`) and the optional offline or release-artifact wheelhouse route.

> Want a zero-credential check first? Run the [Offline Quickstart](docs/getting-started/offline-quick-start.md) (`python -I examples/evaluate_local.py`).

### 2. Set up the model endpoint

```bash
export OPENAI_BASE_URL="https://your-provider.example/v1"
export OPENAI_API_KEY="your-api-key"
export OPENAI_MODEL_NAME="Qwen/Qwen3.5-27B"
```

### 3. Run and analyze with the CLI or Python API

#### CLI

Validate a recipe, execute the evaluation, and export measurements and figures (see [OpenCode Podman setup](docs/getting-started/python-api.md#run-opencode-on-three-aime-tasks) for container-backed runs):

```bash
alphadiana validate configs/examples/aime2026_opencode.yaml
alphadiana compute configs/examples/aime2026_opencode.yaml
alphadiana analyzer results/aime_opencode_cli.jsonl --output-dir figures/aime_opencode_cli
```

#### Python API

Compose an agent, dataset, and scorer, run the evaluation, and analyze the saved artifacts:

![AlphaDiana functional interface](docs/assets/alphadiana-interface.png)

*Component composition and analysis workflow. Use the example below.*

```python
import alphadiana as ad

agent = ad.agent("direct_llm", version="1.0")
data = ad.dataset("MathArena/aime_2026", benchmark="aime", max_tasks=3)
scorer = ad.scorer.create("numeric")

artifacts = ad.runner(run_id="aime_demo").compute(
    agent=agent, data=data, scorer=scorer,
)
ad.analyzer(artifacts).export("figures/aime_demo")
```

<details>
<summary>Reopen, rescore, and add LLM action/failure annotations</summary>

```python
import alphadiana as ad
from alphadiana.results.artifacts import Artifacts

# Reopen and rescore without re-running the agent
saved = Artifacts("results/aime_demo.jsonl")
rescored = saved.rescore(ad.scorer.create("numeric", tolerance=1e-6))

# Optional LLM action & failure annotations (uses ANALYSIS_BASE_URL / ANALYSIS_API_KEY / ANALYSIS_MODEL)
ad.analyzer(saved, judge=True).export("figures/aime_demo_annotated")
```

See the [full Python API guide](docs/getting-started/python-api.md#reopen-and-rescore) for CLI equivalents and container snapshot replay. See [saved-run analysis](docs/analysis/saved-run-analysis.md) for plugins and measurements.

</details>

## Documentation

AlphaDiana connects experiment setup, execution, and analysis through four stages:

1. **Configure:** bind tasks, model and harness, sandbox, scorer, and budgets.
2. **Execute & score:** the runner manages sessions and harnesses; the scorer evaluates answers.
3. **Save evidence:** persist canonical JSONL records, `score_status`, traces, usage, and artifacts.
4. **Analyze & export:** reopen saved runs to compare configurations, inspect behavior, and export tables/figures.

![AlphaDiana system architecture](docs/assets/alphadiana-system.png)

*The runner manages sessions and harnesses; saved evidence connects execution, scoring, and offline analysis.* [Architecture →](docs/architecture/README.md)

| I want to… | Start here |
|---|---|
| **Run** an experiment | [Installation](docs/getting-started/installation.md), [Quick Start](docs/getting-started/quick-start.md), [Configuration](docs/configuration/README.md), [Presets](configs/README.md) |
| **Choose** a benchmark or harness | [Benchmarks](docs/benchmarks/README.md), [Harnesses](docs/harnesses/README.md), [Evaluation Axes](docs/concepts/evaluation-axes.md) |
| **Analyze** or inspect runs | [Python API & Analysis](docs/getting-started/python-api.md), [Dashboard](docs/workspaces/dashboard.md), [Review Workspace](docs/workspaces/native-review-workspace.md) |
| **Extend** the system | [Registries](docs/architecture/registries.md), [Contribution Guide](docs/contribution/README.md), [Validation](docs/development/validation.md) |

## Ecosystem

AlphaDiana builds on **AlphaCore** (shared runtime, process/container, CLI, and GUI foundation) and connects cleanly to sibling systems:

- **Evaluate AlphaApollo workflows:** select the [`apollo` adapter](docs/harnesses/apollo.md) to run AlphaApollo as a subject and retain linked answers and trajectories.
- **Supply evidence to AlphaHebe:** provide verified evaluator verdicts (`valid_scored`), single-rollout diagnostics, or [native token captures](docs/harnesses/native-capture-api.md) under an approved provider profile. [Public Interfaces →](docs/public-interfaces.md)

<details>
<summary>CLI reference</summary>

| Command | Description |
|---|---|
| `alphadiana list-benchmarks` | List benchmarks registered in the active installation |
| `alphadiana validate <config.yaml>` | Validate a config locally before running |
| `alphadiana compute <config.yaml>` | Run tasks and write scored artifacts (`run` alias supported) |
| `alphadiana analyzer <results.jsonl>...` | Compute measurements as JSON; add `--output-dir` to export figures |
| `alphadiana report <results_dir>` | Print Markdown summary reports from saved result JSONL files |

Use `-o key=value` to override config values (e.g. `-o max_concurrent=4`).

</details>

<details>
<summary>Repository layout</summary>

```text
alphadiana/
  api.py, command_api.py   # Python factories and CLI provider operations
  workflows/               # Config, explicit registration (setup/components.py), runner, campaigns
  services/                # Evaluation job orchestration, recovery, and research workspaces
  harness/, integrations/  # Harnesses, Podman/ROCK sandboxes, proxies, capture, AlphaApollo adapters
  benchmarks/              # Built-in task contracts and official verifier adapters
  data_preprocess/         # Prepared dataset builders and schemas
  scorer/, results/        # Scoring, canonical JSONL store, score_status, review workspace
  measurement/, analysis/  # Observational metrics, reference-free measurement, offline analysis & exports
  audit/                   # Optional executed regression probing (e.g. SkySynth KV Auditor)
extensions/                # Optional Bio (alphadiana-bio) and Robotics (alphadiana-robotics) companions
configs/                   # Experiment profiles, examples, acceptance and validation
examples/                  # Executable Python examples and CI fixtures
docs/                      # Guides, registries, architecture, and validation records
tests/                     # Unit, contract, and integration tests
```

</details>

## Citation and acknowledgement

If you find the project helpful, please cite:

```bibtex
@article{zhou2026alphadiana,
  title   = {{AlphaDiana}: A Measurement System for Agents in Verifiable Reasoning Tasks},
  author  = {Zhanke Zhou and Zongze Li and Weikai Huang and Xuan Li and Chentao Cao and Xiao Feng and Xiangyu Lu and Jinbo Hu and Yi Xie and Nico Pelleriti and Shiyang Liu and Menghan Lu and Max Zimmer and Brando Miranda and Jiangchao Yao and Bo Liu and Sanmi Koyejo and Sebastian Pokutta and Bo Han},
  journal = {arXiv preprint arXiv:2610.20675},
  year    = {2026}
}
```

We thank contributors, collaborators, and open-source communities behind [OpenClaw](https://github.com/openclaw/openclaw), [ROCK](https://github.com/alibaba/ROCK), and other tools.

## Related Project

Check out [AlphaApollo](https://alphaapollo.org/), our system for deep agentic reasoning ([arXiv](https://arxiv.org/abs/2510.06261), [GitHub](https://github.com/tmlr-group/AlphaApollo)). · [License](LICENSE) · [Notices](NOTICE.txt)
