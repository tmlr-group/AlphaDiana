<h1 align="center">
  <img src="docs/assets/alphadiana-logo.png" alt="AlphaDiana logo" width="128"><br>
  AlphaDiana
</h1>

**A measurement system for agents on verifiable reasoning tasks.**

AlphaDiana runs a model and its harness against specified tasks, scores each
response, and keeps the evidence needed to explain the result. Use it to compare
model–harness pairs, evaluate changes to tools, skills or memory, or analyze
recorded trajectories and resource use. A harness controls the model's
instructions, tool loop and state over the course of a task.

[Installation](INSTALL.md) · [Quickstart](#quick-start) · [Documentation](docs/README.md) · [Public interfaces](docs/public-interfaces.md) · [Development](#develop-and-extend)

[Workflows](#how-it-fits-together) · [Repository layout](#repository-layout) · [Optional Bio and robotics extensions](extensions/README.md) · [Supported benchmarks](docs/benchmarks/README.md) · [Website](https://alphadiana.org/) · [Paper](https://arxiv.org/abs/2610.20675)

## How it fits together

| Goal | Systems | What you get |
| --- | --- | --- |
| [Run a benchmark](#run-a-benchmark) | AlphaDiana + AlphaCore | Scored task and sample records, run evidence, and analysis. |
| [Evaluate an AlphaApollo workflow](#evaluate-an-alphaapollo-workflow) | AlphaDiana + AlphaCore + AlphaApollo | AlphaDiana scores linked to the subject's answers and trajectories. |
| [Supply evidence to AlphaHebe](#supply-evidence-to-alphahebe) | AlphaDiana + AlphaCore + AlphaHebe | Evaluator verdicts or native captures under a verified provider profile. |

Solid arrows show requests or data handoffs. The dashed arrow points to
AlphaCore, the shared runtime foundation.

### Run a benchmark

Define the tasks, budget, model and harness, then choose a scorer compatible
with the benchmark. DirectLLM is a one-turn baseline. Tool-using harnesses
such as OpenCode have their own environment and tool setup. AlphaDiana
schedules the task/sample pairs, invokes the harness and scorer, and owns
the result store. [Benchmark catalog](docs/benchmarks/README.md#registered-benchmarks-and-default-scorers) ·
[Harness selection](docs/harnesses/README.md) · [DirectLLM quick start](docs/getting-started/quick-start.md)

```mermaid
---
config:
  flowchart:
    rankSpacing: 32
    nodeSpacing: 28
    padding: 12
    wrappingWidth: 210
---
flowchart TB
    accTitle: Run a benchmark with AlphaDiana
    accDescr: A benchmark, harness, and scorer define the evaluation. AlphaDiana dispatches task samples, scores responses, and records evidence. AlphaCore supplies shared execution and process mechanisms.

    RECIPE["Benchmark · harness · scorer"]
    DIANA["<b>AlphaDiana</b><br/>Dispatch and score trials<br/>Write results and evidence"]
    CORE["<b>AlphaCore</b><br/>Shared execution and process mechanisms"]

    RECIPE --> DIANA
    DIANA -.-> CORE

    classDef evaluation fill:#edf5ef,stroke:#658770,color:#1a3524
    classDef foundation fill:#efeef2,stroke:#766e81,color:#292332,stroke-width:2px
    class DIANA evaluation
    class CORE foundation
```

### Evaluate an AlphaApollo workflow

Select the `apollo` adapter with a solver recipe and an evidence directory.
AlphaDiana sends a task ID and public problem text through AlphaApollo's
versioned single-task API. AlphaApollo runs the solver and returns the answer
and trajectory. AlphaDiana keeps the scorer, result record, and evaluation
resume policy. The in-process adapter shares the caller's host boundary. Use
the separately validated isolation profile required by the benchmark for
protected work. [AlphaApollo subject adapter](docs/harnesses/apollo.md)

```mermaid
---
config:
  flowchart:
    rankSpacing: 32
    nodeSpacing: 28
    padding: 12
    wrappingWidth: 210
---
flowchart TB
    accTitle: Evaluate AlphaApollo as a subject
    accDescr: AlphaDiana sends a public task ID and problem to AlphaApollo. AlphaApollo returns an answer and trajectory. AlphaDiana scores the answer and records the run. AlphaCore is the shared runtime foundation.

    subgraph WORKLOAD["Evaluation"]
        direction LR
        DIANA["<b>AlphaDiana</b><br/>Schedule tasks<br/>Score and record outcomes"]
        APOLLO["<b>AlphaApollo</b><br/>Run the solver workflow"]
        DIANA -->|Public task| APOLLO
        APOLLO -->|Answer and trace| DIANA
    end
    CORE["<b>AlphaCore</b><br/>Shared runtime foundation"]

    WORKLOAD -.-> CORE

    classDef application fill:#edf3fb,stroke:#6882a5,color:#192d49
    classDef evaluation fill:#edf5ef,stroke:#658770,color:#1a3524
    classDef foundation fill:#efeef2,stroke:#766e81,color:#292332,stroke-width:2px
    class DIANA evaluation
    class APOLLO application
    class CORE foundation
    style WORKLOAD fill:transparent,stroke:#8893a1,stroke-width:1px
```

### Supply evidence to AlphaHebe

AlphaHebe can bind an approved AlphaDiana provider and request candidate
evaluation or native sampling. A scoring call returns a measured verdict.
A capture call can return native token evidence from a compatible harness.
AlphaHebe controls which evidence its optimization or training route may
consume. [Native capture API](docs/harnesses/native-capture-api.md) ·
[AlphaHebe evaluator integration](https://github.com/tmlr-group/AlphaHebe/blob/main/docs/architecture/diana-integration-contract.md)

```mermaid
---
config:
  flowchart:
    rankSpacing: 32
    nodeSpacing: 28
    padding: 12
    wrappingWidth: 210
---
flowchart TB
    accTitle: Provide evaluation and native capture to AlphaHebe
    accDescr: AlphaHebe sends an evaluation or sampling request to a verified AlphaDiana provider. AlphaDiana runs the configured evaluator or capture harness and returns scores or native capture evidence. AlphaCore supplies shared process and runtime mechanisms.

    subgraph WORKLOAD["Evaluator integration"]
        direction LR
        HEBE["<b>AlphaHebe</b><br/>Request evaluation or sampling"]
        DIANA["<b>AlphaDiana</b><br/>Run the evaluator<br/>or capture harness"]
        HEBE -->|Bound request| DIANA
        DIANA -->|Score or capture| HEBE
    end
    CORE["<b>AlphaCore</b><br/>Shared runtime foundation"]

    WORKLOAD -.-> CORE

    classDef evaluation fill:#edf5ef,stroke:#658770,color:#1a3524
    classDef improvement fill:#f1ebf8,stroke:#856a9b,color:#362344
    classDef foundation fill:#efeef2,stroke:#766e81,color:#292332,stroke-width:2px
    class DIANA evaluation
    class HEBE improvement
    class CORE foundation
    style WORKLOAD fill:transparent,stroke:#8893a1,stroke-width:1px
```

## Inside an evaluation

1. **Bind the workload.** YAML and CLI overrides or the Python factories bind
   the benchmark, harness, scorer, and optional environment. Comparing two
   configurations starts with matching task IDs, sampling settings, and
   budgets, then recording the intended difference.
   [Configuration](docs/configuration/README.md) ·
   [Isolation and fairness](docs/concepts/isolation-and-fairness.md)
2. **Score and commit each outcome.** The harness returns an `AgentResponse`.
   The scorer produces a `ScoreResult`, and `ResultStore` appends the canonical
   outcome for that task and sample. The run manifest, per-task views, lifecycle
   events, and available artifacts sit beside the JSONL. Resume uses committed
   outcomes that match the scorer and refuses uncertain attempts.
   [Engine and runner](docs/architecture/engine-and-runner.md) ·
   [Scoring and results](docs/architecture/scoring-and-results.md)
3. **Read the measurements.** Check `score_status` and planned versus valid
   sample counts before using an aggregate. Token, tool, and probability
   measurements depend on the harness evidence. Reopen saved runs to analyze,
   compare, or export them through the Python API, CLI, or dashboard.
   [Python API and analysis](docs/getting-started/python-api.md) ·
   [Dashboard](docs/workspaces/dashboard.md)

## Install

Select the profile for Python, CLI, plotting, the dashboard, an AlphaApollo
subject, or an OpenCode workload. The installation guide lists the first-party
wheels, extras, and runtime inputs, and shows how to create a clean environment
and verify the wheel selection. [Installation profiles](docs/getting-started/installation.md#install-the-package)

## Quick start

From the checkout, activate the [Python or CLI profile](docs/getting-started/installation.md#install-the-package).
Run a scripted arithmetic subject through the real runner, numeric scorer,
and result store. The fixture needs neither model credentials nor benchmark
downloads.

```sh
run_dir="$(mktemp -d)/evaluation"
python -I examples/evaluate_local.py --output "$run_dir" &&
python -m json.tool "$run_dir/example-summary.json"
```

The summary should show one record, one correct answer, one subject call, and
`resume_unchanged: true`. Inspect `local-example.jsonl` for `valid_scored` and
`local-example/run_manifest.json` for run identity. The full guide adds CLI
readback, figure export, and troubleshooting. The live walkthrough adds a
model endpoint, AIME data, and the OpenCode Podman controller.
[Offline Quickstart](docs/getting-started/offline-quick-start.md) ·
[OpenCode walkthrough](docs/getting-started/python-api.md#run-opencode-on-three-aime-tasks)

## Repository layout

```text
.
├── alphadiana/           Evaluation library and packaged runtime resources
├── configs/
│   ├── experiments/      Published macro runs, component ablations and campaigns
│   ├── examples/         API, single-rollout and native-harness examples
│   ├── acceptance/       Explicit profiles used in acceptance checks
│   ├── macro_runs/       Compatibility snapshots of published macro presets
│   ├── micro_runs/       Compatibility snapshots of component presets
│   ├── robotics/        Compatibility snapshots of robotics presets
│   └── validation/      Recorded configuration validation inputs
├── examples/             Executable Python examples and CI sample inputs
├── install/              Environment, verified wheel and optional ROCK setup
├── scripts/              Operator commands, preflight and validation tools
├── tests/                Unit, contract and integration tests plus fixtures
├── extensions/           Optional Bio and robotics companion wheel sources
├── artifacts/            First-party wheel manifest and registry settings
├── docs/                 Guides, contracts, migration history and run evidence
├── .agents/              Shared development skill bindings
├── .github/              CI, artifact workflows and contribution templates
└── pyproject.toml        Package metadata, extras and command entry points
```

### Inside `alphadiana/`

| Component | What belongs there |
| --- | --- |
| [`api.py`](alphadiana/api.py), [`command_api.py`](alphadiana/command_api.py) | Python factories and the provider operations used by the CLI. |
| [`workflows/`](alphadiana/workflows/) | Configuration, dispatch, single rollouts and campaigns. |
| [`services/`](alphadiana/services/) | Evaluation jobs and recovery, plus research workspace operations. |
| [`harness/`](alphadiana/harness/README.md), [`integrations/`](alphadiana/integrations/) | Harnesses, native bridges, session policy and capture evidence. [Apollo](alphadiana/harness/apollo/README.md) is a harness. System compatibility imports live under integrations. |
| [`benchmarks/`](alphadiana/benchmarks/), [`data_preprocess/`](alphadiana/data_preprocess/README.md) | Built-in benchmark task contracts, verifier adapters and prepared datasets. Bio and robotics owners are under [extensions/](extensions/README.md). |
| [`scorer/`](alphadiana/scorer/), [`results/`](alphadiana/results/) | Answer normalization and scoring, canonical result writes, artifact reads, checkpoint eligibility, run statistics and source-linked review. |
| [`measurement/`](alphadiana/measurement/), [`analysis/`](alphadiana/analysis/README.md) | Evidence and measurement contracts, analysis of saved runs and exports. |
| [`testing/`](alphadiana/testing/) | Reusable fixtures and helpers. |

## Develop and extend

Use the [contribution guide](docs/contribution/README.md) to add a harness or
benchmark and the [test map](tests/README.md) to choose tests. Built-ins are
composed explicitly in
[`workflows/setup/components.py`](alphadiana/workflows/setup/components.py).
The [validation guide](docs/development/validation.md) explains source checks,
independent wheel validation and how to record workload-specific prerequisites.

Use the [package map](alphadiana/README.md#path-migration) for current import
paths and the [0.2 migration](docs/migrations/0.2-canonical-layout.md) for the
original 0.2 cutover. The
[documentation index](docs/README.md) lists current setup guides and the
historical configuration and acceptance records.

## Citation and acknowledgement

Cite the AlphaDiana paper when using the framework in research.

```bibtex
@article{zhou2026alphadiana,
  title = {{AlphaDiana}: A Measurement System for Agents in Verifiable Reasoning Tasks},
  author={Zhanke Zhou and Zongze Li and Weikai Huang and Xuan Li and Chentao Cao and Xiao Feng and Xiangyu Lu and Jinbo Hu and Yi Xie and Nico Pelleriti and Shiyang Liu and Menghan Lu and Max Zimmer and Brando Miranda and Jiangchao Yao and Bo Liu and Sanmi Koyejo and Sebastian Pokutta and Bo Han},
  journal = {arXiv preprint arXiv:2610.20675},
  year = {2026}
}
```

We thank contributors, collaborators and open-source communities behind
[OpenClaw](https://github.com/openclaw/openclaw), [ROCK](https://github.com/alibaba/ROCK)
and other tools.

[Related research on AlphaApollo](https://alphaapollo.org/) · [License](LICENSE) · [Notices](NOTICE.txt)
