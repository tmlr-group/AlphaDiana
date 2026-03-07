## Goal and Requirements
We aim to build AlphaDiana, a clear and practical evaluation system for measuring how well foundation models and agent systems perform on frontier reasoning benchmarks, with a particular focus on OpenClaw-based evaluation.

The architecture should support the first production-ready version of the system. It should therefore be simple, modular, and easy to implement, while still covering the core requirements for evaluation, reproducibility, and extensibility. Avoid unnecessary complexity.

AlphaDiana should support evaluation across the following three dimensions:
- Agent Systems: OpenClaw, ZeroClaw, and future agent systems. All agent systems MUST specify a version tag for reproducing the results.
- Models integration via API calling (either vLLM locally or remote API).
- Benchmarks: HLE, AIME, MATH, FrontierMath, Terminal Bench, OSWorld, and similar reasoning benchmarks
- Sandbox Backends: ROCK, Boxlite, and other execution environments

References:
- OpenClaw: https://github.com/openclaw/openclaw
- ROCK: https://github.com/alibaba/ROCK/tree/master/examples/agents/openclaw
- Boxlite: https://github.com/boxlite-ai/boxlite


## Proposed Architecture
```
┌────────────────────────────────────────────────────────────┐
│                      Experiment Config (YAML)              │
│  model: deepseek-r1    agent: openclaw                     │
│  benchmark: aime2024   sandbox: rock                       │
└──────────────────────────┬─────────────────────────────────┘
                          │
                          ▼
                   ┌──────────────┐
                   │    Runner    │  (orchestrates the loop)
                   └──────┬───────┘
                          │
         ┌────────────────┼────────────────┐
         ▼                ▼                ▼
  ┌────────────┐  ┌──────────────┐  ┌───────────┐
  │  Benchmark  │  │    Agent     │  │  Sandbox  │
  │  (loader +  │  │  (wraps a   │  │ (optional │
  │   scorer)   │  │   Model)    │  │  exec env)│
  └─────┬──────┘  └──────┬───────┘  └─────┬─────┘
        │                │                 │
        │  tasks         │  calls          │  provides
        ├───────────────►│◄────────────────┤  env
        │                │                 │
        │         ┌──────┴───────┐         │
        │         │    Model     │         │
        │         │  (LLM API)   │         │
        │         └──────────────┘         │
        │                                  │
        ▼                                  │
  ┌────────────┐                           │
  │  Scorer    │◄── agent answers ─────────┘
  └─────┬──────┘
        │
        ▼
  ┌────────────┐
  │  Results   │  (JSON lines + summary report)
  └────────────┘
```



## Proposed File Tree and Class
File Tree:

alphadiana/
├── pyproject.toml
├── README.md
├── configs/                          # Experiment configs (YAML)
│   ├── examples/
│   │   ├── openclaw_aime2024.yaml
│   │   ├── zeroclaw_hle.yaml
│   │   └── openclaw_math_rock.yaml
│   └── schema.yaml                   # Config validation schema
│
├── alphadiana/
│   ├── __init__.py
│   ├── cli.py                        # CLI entry point
│   │
│   ├── config/
│   │   ├── __init__.py
│   │   ├── experiment_config.py      # ExperimentConfig dataclass
│   │   └── validator.py              # Config validation logic
│   │
│   ├── runner/
│   │   ├── __init__.py
│   │   ├── runner.py                 # Runner (main orchestrator)
│   │   └── task_dispatcher.py        # TaskDispatcher (parallel/sequential dispatch)
│   │
│   ├── benchmark/
│   │   ├── __init__.py
│   │   ├── base.py                   # Benchmark (ABC), BenchmarkTask dataclass
│   │   ├── registry.py               # BenchmarkRegistry
│   │   ├── aime.py                   # AIMEBenchmark
│   │   ├── math_bench.py             # MATHBenchmark
│   │   ├── hle.py                    # HLEBenchmark
│   │   ├── frontier_math.py          # FrontierMathBenchmark
│   │   ├── terminal_bench.py         # TerminalBenchBenchmark
│   │   └── osworld.py                # OSWorldBenchmark
│   │
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── base.py                   # Agent (ABC), AgentResponse dataclass
│   │   ├── registry.py               # AgentRegistry
│   │   ├── openclaw.py               # OpenClawAgent
│   │   └── zeroclaw.py               # ZeroClawAgent
│   │
│   ├── sandbox/
│   │   ├── __init__.py
│   │   ├── base.py                   # Sandbox (ABC)
│   │   ├── registry.py               # SandboxRegistry
│   │   ├── local.py                  # LocalSandbox (no isolation, direct exec)
│   │   ├── rock.py                   # ROCKSandbox
│   │   └── boxlite.py                # BoxliteSandbox
│   │
│   ├── scorer/
│   │   ├── __init__.py
│   │   ├── base.py                   # Scorer (ABC), ScoreResult dataclass
│   │   ├── exact_match.py            # ExactMatchScorer
│   │   ├── numeric.py                # NumericScorer (tolerance-based)
│   │   └── llm_judge.py              # LLMJudgeScorer
│   │
│   ├── results/
│   │   ├── __init__.py
│   │   ├── result_store.py           # ResultStore (append JSONL + read)
│   │   └── report.py                 # ReportGenerator (summary stats, markdown)
│   │
│   └── utils/
│       ├── __init__.py
│       ├── logging.py                # Structured logging setup
│       ├── retry.py                  # Retry/backoff helpers
│       └── versioning.py             # Agent/benchmark version resolution
│
├── tests/
│   ├── test_config.py
│   ├── test_runner.py
│   ├── test_benchmarks.py
│   ├── test_agents.py
│   ├── test_sandboxes.py
│   ├── test_scorers.py
│   └── test_results.py
│
└── results/                          # Default output directory (gitignored)
    └── .gitkeep


Module & Class Descriptions
1. config/ — Experiment Configuration
ExperimentConfig (experiment_config.py)
Dataclass parsed from a YAML config file. Single source of truth for one evaluation run.
ExperimentConfig
├── run_id: str                       # Auto-generated or user-specified
├── agent_name: str                   # e.g., "openclaw"
├── agent_version: str                # e.g., "v0.3.1" (REQUIRED)
├── agent_config: dict                # Pass-through config for the agent (includes model settings)
├── benchmark_name: str               # e.g., "aime2024"
├── benchmark_config: dict            # Benchmark-specific params (split, subset, etc.)
├── sandbox_name: str | None          # e.g., "rock", "boxlite", or None (no sandbox)
├── sandbox_config: dict              # Sandbox-specific params
├── scorer_name: str                  # e.g., "exact_match", "numeric", "llm_judge"
├── scorer_config: dict               # Scorer-specific params (tolerance, judge model, etc.)
├── max_concurrent: int               # Parallelism for task dispatch
├── output_dir: str                   # Where to write results
└── metadata: dict                    # Free-form tags (user, notes, hardware, etc.)

ConfigValidator (validator.py)
Validates an ExperimentConfig against the schema: checks required fields, verifies agent version is pinned, validates cross-field constraints (e.g., TerminalBench requires a sandbox).
ConfigValidator
├── validate(config: ExperimentConfig) -> list[str]   # Returns list of errors (empty = valid)
└── load_and_validate(yaml_path: str) -> ExperimentConfig


2. runner/ — Orchestration
Runner (runner.py)
Top-level orchestrator. Loads config, initializes components via registries, runs the eval loop, and writes results.
Runner
├── __init__(config: ExperimentConfig)
├── setup()                           # Resolve & instantiate agent, benchmark, sandbox, scorer
├── run() -> RunSummary               # Main loop: load tasks → dispatch → collect → score → store
└── teardown()                        # Cleanup sandbox sessions, flush results

run() flow:
benchmark.load_tasks() → list of BenchmarkTask
For each task (via TaskDispatcher): a. sandbox.create_session() (if sandbox is configured) b. agent.solve(task, sandbox_session) → AgentResponse c. scorer.score(task, response) → ScoreResult d. result_store.append(task, response, score)
report_generator.generate(result_store) → summary
TaskDispatcher (task_dispatcher.py)
Handles sequential or concurrent dispatch of tasks to the agent, with rate limiting and error isolation.
TaskDispatcher
├── __init__(max_concurrent: int)
├── dispatch(tasks, solve_fn) -> list[TaskOutcome]    # solve_fn wraps agent+sandbox+scorer per task
└── _handle_failure(task, error) -> TaskOutcome        # Logs error, returns failed outcome


3. benchmark/ — Benchmark Loading & Task Definition
BenchmarkTask (dataclass, base.py)
BenchmarkTask
├── task_id: str                      # Unique within the benchmark
├── problem: str                      # The problem statement / prompt
├── ground_truth: Any                 # Expected answer (string, number, structured)
├── metadata: dict                    # Difficulty, domain, tags, etc.
└── attachments: dict[str, bytes]     # Optional files (images, code, etc.)

Benchmark (ABC, base.py)
Benchmark (ABC)
├── name: str
├── load_tasks(config: dict) -> list[BenchmarkTask]   # Fetch/parse dataset, return tasks
└── default_scorer() -> str                           # Suggest a scorer name (can be overridden)

Concrete Benchmarks
Class
File
Notes
AIMEBenchmark
aime.py
Loads AIME competition problems. Numeric answers.
MATHBenchmark
math_bench.py
MATH dataset (Hendrycks). LaTeX answer extraction.
HLEBenchmark
hle.py
Humanity's Last Exam. Mixed answer types.
FrontierMathBenchmark
frontier_math.py
FrontierMath problems. Numeric with tolerance.
TerminalBenchBenchmark
terminal_bench.py
Requires sandbox. Evaluates terminal interactions.
OSWorldBenchmark
osworld.py
Requires sandbox. Desktop environment tasks.

BenchmarkRegistry (registry.py)
BenchmarkRegistry
├── register(name: str, cls: type[Benchmark])
├── get(name: str) -> type[Benchmark]
└── list() -> list[str]

All concrete benchmarks self-register via a decorator or explicit call at import time.

4. agent/ — Agent System Wrappers
AgentResponse (dataclass, base.py)
AgentResponse
├── answer: Any                       # Final answer extracted from agent output
├── trajectory: list[dict]            # Step-by-step trace (tool calls, reasoning, etc.)
├── raw_output: str                   # Full raw output from the agent
├── token_usage: dict                 # {"prompt_tokens": int, "completion_tokens": int}
├── wall_time_sec: float              # Wall-clock time for this task
└── metadata: dict                    # Agent-specific extras

Agent (ABC, base.py)
Agent (ABC)
├── name: str
├── version: str                      # Pinned version tag (REQUIRED)
├── setup(config: dict)               # Initialize agent with model/config from ExperimentConfig.agent_config
├── solve(task: BenchmarkTask, sandbox: Sandbox | None) -> AgentResponse
└── teardown()

Key design point: the model is configured inside the agent (via agent_config), not as a separate top-level component. This matches how OpenClaw and similar systems work — the agent owns its model configuration.
Concrete Agents
Class
File
Notes
OpenClawAgent
openclaw.py
Wraps OpenClaw CLI/SDK. Passes model config through.
ZeroClawAgent
zeroclaw.py
Wraps ZeroClaw. Minimal agent, direct LLM prompting.

AgentRegistry (registry.py)
Same pattern as BenchmarkRegistry.

5. sandbox/ — Execution Environments
SandboxSession (dataclass, base.py)
SandboxSession
├── session_id: str
├── execute(command: str) -> ExecutionResult
├── upload(filename: str, content: bytes)
├── download(filename: str) -> bytes
└── close()

ExecutionResult (dataclass, base.py)
ExecutionResult
├── exit_code: int
├── stdout: str
├── stderr: str
└── wall_time_sec: float

Sandbox (ABC, base.py)
Sandbox (ABC)
├── name: str
├── setup(config: dict)               # Initialize connections, pull images, etc.
├── create_session() -> SandboxSession
└── teardown()

Concrete Sandboxes
Class
File
Notes
LocalSandbox
local.py
Direct subprocess execution. No isolation.
ROCKSandbox
rock.py
Wraps Alibaba ROCK container execution.
BoxliteSandbox
boxlite.py
Wraps Boxlite cloud sandbox API.

SandboxRegistry (registry.py)
Same pattern as above.

6. scorer/ — Answer Evaluation
ScoreResult (dataclass, base.py)
ScoreResult
├── correct: bool
├── score: float                      # 0.0–1.0 (supports partial credit)
├── expected: Any
├── predicted: Any
├── rationale: str                    # Explanation of score (useful for LLM judge)
└── metadata: dict

Scorer (ABC, base.py)
Scorer (ABC)
├── name: str
├── setup(config: dict)
└── score(task: BenchmarkTask, response: AgentResponse) -> ScoreResult

Concrete Scorers
Class
File
Notes
ExactMatchScorer
exact_match.py
Normalized string comparison.
NumericScorer
numeric.py
Float comparison with configurable tolerance.
LLMJudgeScorer
llm_judge.py
Uses an LLM to judge correctness (for open-ended).


7. results/ — Storage & Reporting
ResultStore (result_store.py)
Append-only JSONL storage. Each line is one task result.
ResultStore
├── __init__(output_dir: str, run_id: str)
├── append(task: BenchmarkTask, response: AgentResponse, score: ScoreResult)
├── load() -> list[dict]              # Read back all results for this run
└── path: str                         # Path to the .jsonl file

JSONL record schema:
{
  "task_id": str,
  "problem": str,
  "ground_truth": Any,
  "predicted": Any,
  "correct": bool,
  "score": float,
  "rationale": str,
  "trajectory": list[dict],
  "token_usage": dict,
  "wall_time_sec": float,
  "timestamp": str (ISO 8601)
}

ReportGenerator (report.py)
Produces a summary from stored results.
ReportGenerator
├── generate(result_store: ResultStore, config: ExperimentConfig) -> RunSummary
└── to_markdown(summary: RunSummary) -> str

RunSummary (dataclass, report.py)
RunSummary
├── run_id: str
├── agent: str
├── agent_version: str
├── benchmark: str
├── total_tasks: int
├── completed: int
├── failed: int
├── accuracy: float
├── mean_score: float
├── mean_wall_time_sec: float
├── total_tokens: dict
├── per_category: dict[str, float]    # Accuracy broken down by metadata tags
└── timestamp: str


8. utils/ — Shared Utilities
Class/Function
File
Purpose
setup_logging()
logging.py
Structured JSON logging with run_id context.
retry_with_backoff()
retry.py
Decorator for retrying flaky API calls.
resolve_agent_version()
versioning.py
Pin and verify agent version from git tag or package.


9. cli.py — Command-Line Interface
CLI commands:
├── alphadiana run <config.yaml>              # Run an experiment
├── alphadiana validate <config.yaml>         # Validate config without running
├── alphadiana report <results_dir>           # Generate report from existing results
└── alphadiana list-benchmarks                # List registered benchmarks


Example Config (configs/examples/openclaw_aime2024.yaml)
run_id: "openclaw-deepseek-r1-aime2024-001"

agent:
  name: openclaw
  version: "v0.3.1"                   # REQUIRED: pinned version
  config:
    model: deepseek-r1
    api_base: "http://localhost:8000/v1"
    temperature: 0.0
    max_tokens: 8192

benchmark:
  name: aime2024
  config:
    split: "test"

sandbox: null                          # AIME doesn't need code execution

scorer:
  name: numeric
  config:
    tolerance: 1e-6

max_concurrent: 4
output_dir: "./results"
metadata:
  author: "zjk"
  gpu: "A800"
  notes: "baseline run"



## Reference Code
We've already ran OpenClaw in Rock. Specific reference documents are available at https://github.com/alibaba/ROCK/tree/master/examples/agents/openclaw 

Here are some other codebases you might also refer to:
- Boxlite (sandbox) https://github.com/boxlite-ai/boxlite/blob/main/examples/python/06_ai_agents/README.md?plain=1 
- OpenClaw: https://github.com/openclaw/openclaw/blob/main/README.md 
- Math Benchmarks evluation (e.g., AIME): https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/core/environments/informal_math_training/utils/qwen_math.py
- Server models using vllm: https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/utils/ray_serve_llm.py


## Implement Code
Now, please implement the code for AlpaDiana in /data2/chentao/code/AlphaDian