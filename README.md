<div align="center">

<img src="docs/assets/alphadiana-logo.png" alt="AlphaDiana logo" width="120" />

# AlphaDiana

**A measurement system for agents on verifiable reasoning tasks.**

[![Paper](https://img.shields.io/badge/arXiv-2610.20675-b31b1b.svg)](https://arxiv.org/abs/2610.20675)
[![Website](https://img.shields.io/badge/Website-alphadiana.org-1f6feb.svg)](https://alphadiana.org/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](pyproject.toml)
[![License](https://img.shields.io/badge/License-Apache_2.0-2da44e.svg)](LICENSE)
[![Version](https://img.shields.io/badge/Release-0.2.4-6e7781.svg)](pyproject.toml)

AlphaDiana runs a model and its harness against verifiable tasks, scores each outcome under an explicit contract, and retains the evidence needed to explain, audit, rescore, and compare runs.

[Quick Start](#quick-start) · [Benchmarks](#benchmarks) · [Harnesses & Axes](#harnesses-axes-and-environments) · [Scoring & Analysis](#scoring-metrics-and-analysis) · [Architecture](#inside-an-evaluation) · [Dashboard](#dashboard-and-workspaces) · [Ecosystem](#ecosystem-how-it-fits-together) · [Docs](docs/README.md)

</div>

---

![AlphaDiana execution and measurement overview](docs/assets/alphadiana-overview.png)

> [!TIP]
> **Why a measurement system, not just an eval script?**
> A **harness** controls a model's prompts, tool loop, skills, and state. AlphaDiana separates **execution**, **authoritative scoring**, **read-only observational metrics**, and **offline process analysis** so you can compare model–harness pairs fairly, ablate tools/skills/memory, inspect post-tool entropy and failures, and rescore saved runs without re-running the solver.

---

## Quick start

### 1. Install

```bash
# See docs/getting-started/installation.md (or INSTALL.md) for verified wheel profiles
pip install -e ".[cli,analysis]"          # Python API + CLI + plotting
pip install -e ".[dashboard,workspace]"   # Evaluation dashboard & review/research workspaces
pip install -e ".[bio]"                   # Optional Bio companion (alphadiana-bio)
pip install -e ".[robotics]"              # Optional Robotics companion (alphadiana-robotics)
```

### 2. Zero-credential offline smoke test

```sh
run_dir="$(mktemp -d)/evaluation"
python -I examples/evaluate_local.py --output "$run_dir" &&
python -m json.tool "$run_dir/example-summary.json"
```

Verifies the real runner, numeric scorer, canonical JSONL store (`score_status: valid_scored`), and resume policy (`resume_unchanged: true`) with no credentials or downloads. [Offline Quickstart](docs/getting-started/offline-quick-start.md)

### 3. Run and analyze (Python API or CLI)

<table>
<tr>
<th>Python API</th>
<th>CLI</th>
</tr>
<tr>
<td>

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

</td>
<td>

```bash
alphadiana list-benchmarks

alphadiana validate configs/examples/aime2026_opencode.yaml
alphadiana compute configs/examples/aime2026_opencode.yaml
alphadiana analyzer results/aime_opencode_cli.jsonl \
  --output-dir figures/aime_opencode_cli
```

</td>
</tr>
</table>

[DirectLLM quick start](docs/getting-started/quick-start.md) · [OpenCode Podman walkthrough](docs/getting-started/python-api.md#run-opencode-on-three-aime-tasks) · [Single rollout](docs/getting-started/single-rollout.md)

---

## Benchmarks

**25+ registered suites** across 6 domains (built-ins composed in [`components.py`](alphadiana/workflows/setup/components.py); companions discovered automatically when installed). Run `alphadiana list-benchmarks` to list suites active in your environment.

```mermaid
flowchart LR
    ROOT["AlphaDiana Benchmarks\n25+ suites"]

    ROOT --> R["Reasoning & Multimodal\naime · gpqa_diamond\nhle · hle_verified\nimo_answerbench · mmmu_pro\ncustom"]
    ROOT --> S["SWE, Terminal & Systems\nswe_bench · terminal_bench2\nsky_harbor · skysynth_kvstore"]
    ROOT --> A["Algorithms, Kernels & Opt\nale_bench · frontier_cs\nflashinfer_bench · evox_native\nevox_problems · math_optimization"]
    ROOT --> P["Prepared & Regression\nprepared · review_cases"]
    ROOT --> B["Bio Companion\n(alphadiana[bio])\ngears_perturb · perturbhd"]
    ROOT --> RB["Robotics Companion\n(alphadiana[robotics])\nlibero · liberopro\nrobocasa · robodojo"]

    classDef root fill:#1e3a5f,stroke:#102a43,color:#ffffff,stroke-width:2px
    classDef blue fill:#eef4fb,stroke:#4a78a8,color:#102a43
    classDef green fill:#edf5ef,stroke:#4d8060,color:#1a3524
    classDef amber fill:#fdf6e9,stroke:#b08036,color:#3d2e0f
    classDef slate fill:#f2f4f7,stroke:#64748b,color:#1e293b
    classDef teal fill:#eaf6f6,stroke:#3d8080,color:#133a3a
    classDef purple fill:#f3eef9,stroke:#7b60a0,color:#2d1f42

    class ROOT root
    class R blue
    class S green
    class A amber
    class P slate
    class B teal
    class RB purple
```

**Guides:** [Full benchmark catalog](docs/benchmarks/README.md) · [AIME](docs/benchmarks/aime.md) · [GPQA](docs/benchmarks/gpqa-diamond.md) · [HLE](docs/benchmarks/hle.md) · [IMO](docs/benchmarks/imo-answerbench.md) · [MMMU-Pro](docs/benchmarks/mmmu-pro.md) · [SWE-bench](docs/benchmarks/swebench-verified.md) · [TB2](docs/benchmarks/terminal-bench-2.md) · [FlashInfer](docs/benchmarks/flashinfer-bench.md) · [SkyDiscover / EvoX](docs/benchmarks/skydiscover-tasks.md) · [Sky Harbor](docs/benchmarks/sky-harbor.md) · [Math Opt](docs/benchmarks/math-optimization.md) · [KV Auditor](docs/validation/auditor.md) · [Bio](extensions/bio/README.md) · [Robotics](extensions/robotics/README.md)

---

## Harnesses, axes, and environments

AlphaDiana cleanly decouples **which agent loop runs**, **which capability axes are toggled**, and **which isolation boundary hosts the workload**:

```mermaid
flowchart LR
    subgraph H["Harnesses & Adapters"]
        direction TB
        H1["Direct Baseline\ndirect_llm"]
        H2["Generic Agentic\nopencode · openclaw · zeroclaw"]
        H3["Native Podman & Capture\npi · deepseek_harness"]
        H4["Benchmark-Native\nsweagent · terminus2\nswebench_docker · terminal_bench2_*"]
        H5["System & Workspace\napollo · studio_llm"]
        H6["Bio & Robotics Companions\ndirect_bio · gears · direct_vla\napollo_robotics · apollo_robot_pi\napollo_direct_vla · apollo_robotics_replay"]
    end

    subgraph X["Controlled Axes & Proxies"]
        direction TB
        X1["Tool Axis\nFull vs. tool-filtered"]
        X2["Skill Axis\nMath / general bundles"]
        X3["Memory Axis\nintra_task · cross_sample\ncross_task · build / frozen"]
        X4["Observability Proxies\nLogprob · tool-filter\nnative token capture"]
    end

    subgraph E["Execution Environments"]
        direction TB
        E1["local\nRestricted host"]
        E2["podman\nRootless containers"]
        E3["rock\nRemote container sandbox"]
        E4["swebench_container\nTask-bound Docker/Podman"]
        E5["Harbor / Simulators\nTB2 · Bio · VLA workers"]
    end

    H --> X --> E

    classDef h fill:#eef4fb,stroke:#4a78a8,color:#102a43
    classDef x fill:#fdf6e9,stroke:#b08036,color:#3d2e0f
    classDef e fill:#eaf6f6,stroke:#3d8080,color:#133a3a
    class H1,H2,H3,H4,H5,H6 h
    class X1,X2,X3,X4 x
    class E1,E2,E3,E4,E5 e
```

**Guides:** [Harnesses overview](docs/harnesses/README.md) · [DirectLLM](docs/harnesses/direct-llm.md) · [OpenCode](docs/harnesses/opencode.md) · [OpenClaw](docs/harnesses/openclaw.md) · [ZeroClaw](docs/harnesses/zeroclaw.md) · [Native Podman (Pi / DeepSeek)](docs/harnesses/native-podman.md) · [Pi training capture](docs/harnesses/pi-training.md) · [Pi-Harbor](docs/harnesses/pi-harbor.md) · [Apollo adapter](docs/harnesses/apollo.md) · [Evaluation axes](docs/concepts/evaluation-axes.md) · [Sandboxes](docs/architecture/sandboxes.md) · [Podman readiness](docs/harnesses/podman-runtime-readiness.md)

---

## Scoring, metrics, and analysis

Four isolated measurement layers guarantee that optional observations or post-hoc plugins never alter authoritative benchmark scores:

```mermaid
flowchart TB
    EXEC["Execution Output\nAgentResponse + traces + artifacts"] --> L1

    subgraph L1["1. Authoritative Scorers (ScorerRegistry)"]
        direction LR
        S1["Generic Scorers\nexact_match · numeric · integer_answer\nmath_verify · llm_judge · prepared_answer"]
        S2["Domain Verifiers & Continuous Contracts\nimo_verify · swe_bench · terminal_bench2\nale_bench · frontier_cs · flashinfer_bench\nevox_native · evox_problems · hle_verified\nmath_optimization · sky_harbor · skysynth_kvstore\ngears_perturb · perturbhd · native_episode · apollo_*"]
    end

    L1 --> STORE["Canonical ResultStore\n{run_id}.jsonl · run_manifest.json\nscore_status · logprob sidecars"]

    STORE --> L2["2. Observational Metrics (MetricRegistry, read-only)\nCore: answer_length\nBio: profile_delta_pearson · profile_all_gene_pearson\nprofile_mae · profile_pds · profile_des · profile_delta_mean"]

    STORE --> L3["3. Offline & Judge Analysis (alphadiana/analysis/)\nExecutionMetrics: Accuracy · Pass@k · Avg@k · Sequential@k · Tokens · Time\nEntropyAnalysis: Post-tool top-K entropy · length vs. entropy\nOptional --judge: 6-class ActionAnnotations · FailureAnnotations · insights/\nBio Analysis: Pertpy energy distance & stats · BioLLM batch & UMAP\nOffline Rescoring: Artifacts.rescore() & verifier snapshot replay"]

    L4["4. Reference-Free Measurement (alphadiana/measurement/)\nalpha-measure-build · alpha-measure-evaluate · alpha-measure-calibrate\nProtected calibration manifests · HLE projection · candidate Python sandbox"] -.-> STORE

    classDef exec fill:#eef4fb,stroke:#4a78a8,color:#102a43
    classDef score fill:#edf5ef,stroke:#4d8060,color:#1a3524
    classDef store fill:#1e3a5f,stroke:#102a43,color:#ffffff,stroke-width:2px
    classDef obs fill:#fdf6e9,stroke:#b08036,color:#3d2e0f
    classDef ana fill:#f3eef9,stroke:#7b60a0,color:#2d1f42
    classDef ref fill:#f2f4f7,stroke:#64748b,color:#1e293b

    class EXEC exec
    class S1,S2 score
    class STORE store
    class L2 obs
    class L3 ana
    class L4 ref
```

> [!IMPORTANT]
> Always check `score_status` (`valid_scored` vs. `verifier_error`, `scorer_error`, `timeout`, etc.) and planned vs. valid sample counts before comparing aggregate metrics. See [Scoring & results](docs/architecture/scoring-and-results.md) · [Built-in measurements](docs/getting-started/python-api.md#built-in-measurements) · [Analysis guides](docs/analysis/README.md) · [Registries](docs/architecture/registries.md)

---

## Inside an evaluation

![AlphaDiana 6-stage system architecture](docs/assets/alphadiana-system.png)

1. **Bind the workload.** YAML + CLI overrides or Python factories bind benchmark, harness, scorer, and sandbox under matched task IDs, sampling parameters, and budgets. [Configuration](docs/configuration/README.md) · [Isolation and fairness](docs/concepts/isolation-and-fairness.md)
2. **Execute, score, and commit.** Each harness emits an `AgentResponse`; the scorer produces a `ScoreResult`; `ResultStore` appends the canonical `(task_id, sample_index)` outcome beside `run_manifest.json`, per-task views, logprob sidecars, and attempt artifacts. Resume reuses only committed outcomes matching the scorer and refuses uncertain attempts. [Engine & runner](docs/architecture/engine-and-runner.md)
3. **Analyze, review, and export.** Reopen saved runs through the Python API, CLI, or web workspaces to compute tables, export PDF/SVG/PNG figures, annotate failures, or freeze regression cases.

---

## Dashboard and workspaces

Install `alphadiana[dashboard]` or `alphadiana[workspace]` to launch and monitor evaluation jobs, inspect per-task sample matrices, review token/latency breakdowns, and freeze source-linked regression cases in the browser.

<table>
<tr>
<td width="50%">
<img src="docs/assets/dashboard-create.png" alt="AlphaDiana New Evaluation UI" />
<p align="center"><sub><b>New Evaluation</b> — bind benchmark, harness, model endpoint, scorer, and concurrency.</sub></p>
</td>
<td width="50%">
<img src="docs/assets/dashboard-results.png" alt="AlphaDiana Results Dashboard" />
<p align="center"><sub><b>Results View</b> — Accuracy, Pass@k / Avg@k, per-task matrix, token usage, and timing.</sub></p>
</td>
</tr>
</table>

[Evaluation dashboard](docs/workspaces/dashboard.md) · [Review workspace](docs/workspaces/native-review-workspace.md) · [Research workspace](docs/workspaces/native-research-workspace.md)

---

## Ecosystem: how it fits together

AlphaDiana runs standalone on **AlphaCore** (shared runtime, CLI, and GUI foundation) and connects cleanly to **AlphaApollo** (as an evaluated solver subject) and **AlphaHebe** (as a verified evidence and native-capture provider).

```mermaid
flowchart TB
    RECIPE["Benchmark · Harness · Scorer · Env"] --> DIANA["AlphaDiana\nDispatch trials · Score outcomes\nPersist evidence · Offline analysis"]
    DIANA <-->|"Public task / Answer & trace\n(EXECUTION_API_VERSION == 1)"| APOLLO["AlphaApollo (optional)\nSolver workflow subject"]
    HEBE["AlphaHebe (optional)\nOptimization & training"] <-->|"Bound request / Verdict or capture\n(NATIVE_CAPTURE_API_VERSION == 1)"| DIANA
    DIANA -.-> CORE["AlphaCore\nShared runtime, process, container, CLI & GUI foundation"]
    APOLLO -.-> CORE
    HEBE -.-> CORE

    classDef diana fill:#edf5ef,stroke:#658770,color:#1a3524,stroke-width:2px
    classDef apollo fill:#edf3fb,stroke:#6882a5,color:#192d49
    classDef hebe fill:#f1ebf8,stroke:#856a9b,color:#362344
    classDef core fill:#efeef2,stroke:#766e81,color:#292332,stroke-width:2px

    class DIANA diana
    class APOLLO apollo
    class HEBE hebe
    class CORE core
```

- **Standalone evaluation (AlphaDiana + AlphaCore):** Scored JSONL, manifests, offline analysis, and dashboard. [Quick start](#quick-start)
- **Evaluate AlphaApollo (`apollo` adapter):** Sends public task ID + problem through AlphaApollo's versioned single-task API and records trajectories under `alphadiana.apollo-response.v1`. [Apollo adapter](docs/harnesses/apollo.md)
- **Supply evidence to AlphaHebe:** Provides verified verdicts (`valid_scored`), `run_single` diagnostics, or native token captures under an approved provider profile. [Public interfaces](docs/public-interfaces.md#supply-evaluation-evidence-to-hebe) · [Native capture API](docs/harnesses/native-capture-api.md)

---

## Repository layout

```text
.
├── alphadiana/           Evaluation library, registries, analysis, and packaged runtime resources
├── configs/
│   ├── experiments/      Published macro runs, component ablations (Tool/Skill/Memory), and campaigns
│   ├── examples/         API, single-rollout, auditor, and native-harness examples
│   ├── acceptance/       Explicit profiles used in acceptance checks
│   ├── flashinfer_bench/ FlashInfer benchmark configuration recipes
│   ├── gears/            GEARS perturbation replay configurations
│   ├── macro_runs/       Compatibility snapshots of published macro presets
│   ├── micro_runs/       Compatibility snapshots of component presets
│   ├── robotics/         Compatibility snapshots of robotics presets
│   └── validation/       Recorded configuration validation inputs
├── examples/             Executable Python examples and CI sample inputs
├── extensions/           Optional Bio (alphadiana-bio) and Robotics (alphadiana-robotics) companion packages
├── install/              Environment, verified wheel, and optional ROCK setup
├── scripts/              Operator commands, preflight, and validation tools
├── tests/                Unit, contract, and integration tests plus fixtures
├── artifacts/            First-party wheel manifest and registry settings
├── docs/                 Guides, contracts, migration history, and run evidence
├── .agents/              Shared development skill bindings
├── .github/              CI, artifact workflows, and contribution templates
└── pyproject.toml        Package metadata, extras, and CLI entry points
```

<details>
<summary><b>Inside <code>alphadiana/</code></b></summary>

- [`api.py`](alphadiana/api.py), [`command_api.py`](alphadiana/command_api.py) — Python factories (`ad.agent`, `ad.dataset`, `ad.scorer`, `ad.runner`, `ad.analyzer`) and CLI provider operations.
- [`workflows/`](alphadiana/workflows/) — Configuration, explicit built-in composition (`setup/components.py`), dispatch, single rollouts, and campaigns.
- [`services/`](alphadiana/services/) — Evaluation job orchestration, recovery, and research workspace services.
- [`harness/`](alphadiana/harness/README.md), [`integrations/`](alphadiana/integrations/) — Harnesses, native Podman bridges, environments, proxies, capture evidence, and cross-system adapters ([Apollo](alphadiana/harness/apollo/README.md)).
- [`benchmarks/`](alphadiana/benchmarks/README.md), [`data_preprocess/`](alphadiana/data_preprocess/README.md) — Built-in task contracts, verifier adapters, and prepared datasets (Bio & Robotics live in [`extensions/`](extensions/README.md)).
- [`scorer/`](alphadiana/scorer/README.md), [`results/`](alphadiana/results/) — Extraction, scoring, canonical JSONL writes, artifact reads, checkpoint eligibility, statistics, and source-linked review.
- [`measurement/`](alphadiana/measurement/README.md), [`analysis/`](alphadiana/analysis/README.md) — Observational metrics, reference-free measurement contracts, offline run analysis, LLM annotations, and figure/table exports.
- [`audit/`](alphadiana/audit/) — Optional executed regression probing and repair (e.g., SkySynth KV Auditor).
- [`testing/`](alphadiana/testing/) — Reusable fixtures and helpers.

</details>

---

## Develop and extend

- **Add a benchmark, harness, scorer, or metric:** [Contribution guide](docs/contribution/README.md) · register built-ins in [`alphadiana/workflows/setup/components.py`](alphadiana/workflows/setup/components.py).
- **Test & validate:** [Test map](tests/README.md) · [Validation guide](docs/development/validation.md).
- **Imports & migrations:** [Package map](alphadiana/README.md#path-migration) · [0.2 migration](docs/migrations/0.2-canonical-layout.md) · [Documentation index](docs/README.md).

---

## Citation and acknowledgement

```bibtex
@article{zhou2026alphadiana,
  title   = {{AlphaDiana}: A Measurement System for Agents in Verifiable Reasoning Tasks},
  author  = {Zhanke Zhou and Zongze Li and Weikai Huang and Xuan Li and Chentao Cao and Xiao Feng and Xiangyu Lu and Jinbo Hu and Yi Xie and Nico Pelleriti and Shiyang Liu and Menghan Lu and Max Zimmer and Brando Miranda and Jiangchao Yao and Bo Liu and Sanmi Koyejo and Sebastian Pokutta and Bo Han},
  journal = {arXiv preprint arXiv:2610.20675},
  year    = {2026}
}
```

We thank contributors, collaborators, and open-source communities behind [OpenClaw](https://github.com/openclaw/openclaw), [ROCK](https://github.com/alibaba/ROCK), and other tools.

[Related research on AlphaApollo](https://alphaapollo.org/) · [License](LICENSE) · [Notices](NOTICE.txt)
