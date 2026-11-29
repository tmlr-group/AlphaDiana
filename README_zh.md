<h1 align="center">
  <img src="docs/assets/alphadiana-logo.png" alt="AlphaDiana" width="128"><br>
  <b>AlphaDiana：面向可验证推理任务的 <br> 智能体评测与测量系统</b>
</h1>

<p align="center">
  <a href="https://alphadiana.org/"><img src="https://img.shields.io/badge/Project%20Website-AlphaDiana-1f6feb"></a>
  <a href="https://arxiv.org/abs/2610.20675"><img src="https://img.shields.io/badge/arXiv-2610.20675-b31b1b"></a>
  <a href="docs/README.md"><img src="https://img.shields.io/badge/Docs-AlphaDiana-105864"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-2da44e"></a>
</p>

<p align="center">
  <a href="README.md">English</a> | 中文
</p>

在可验证任务上跨模型与执行框架（harness）对比得分、资源消耗与执行轨迹。关于智能体行为、组件消融与效率的更多实验和分析，请参阅[**论文**](https://arxiv.org/abs/2610.20675)。

AlphaDiana 在各类基准测试上运行智能体，依据显式契约对答案进行评分，并保存完整的执行证据，以支持离线分析与重评分。

[**系统定位**](#系统定位) | [**为什么选择 AlphaDiana**](#为什么选择-alphadiana) | [**能力全景**](#能力全景) | [**快速开始**](#快速开始) | [**文档与架构**](#文档与架构) | [**生态集成**](#生态集成) | [**引用与致谢**](#引用与致谢)

## 系统定位

**执行框架（harness）**控制模型如何使用提示词、工具、技能与持久化状态。更换执行框架可能会改变模型行为；AlphaDiana 将权威评分直接与执行证据关联起来。

![AlphaDiana 的定位](docs/assets/alphadiana-motivation.png)

*模型、执行框架与执行配置共同塑造智能体在宏观（轨迹级）与微观（组件级）评测中的行为表现。*

## 为什么选择 AlphaDiana？

- **横向对比智能体：** 在统一的任务、采样预算与隔离设置下评估不同的模型–执行框架组合。
- **深入诊断失败原因：** 通过 `score_status`、工具交互记录、工具调用后熵（post-tool entropy）以及保存的动作模式追溯错误答案。
- **测试组件影响：** 对工具、技能或记忆进行消融实验，并在记录的预算下对比评测结果。
- **离线复盘与重评分：** 直接对保存的 JSONL 执行证据（包括容器验证器快照）重新分析或重评分，无需重跑求解器。

![AlphaDiana 执行与测量总览](docs/assets/alphadiana-overview.png)

*执行过程会产出规范化的轨迹与产物。论文示例展示了基准测试得分、失败标签分布、输出 token 消耗以及移除工具所带来的影响。*

## 能力全景

下表按配置、运行、测量与扩展四个层级概览系统能力；点击链接可查看完整目录与运行时指南。

| 层级 | 维度 | 覆盖范围 |
|---|---|---|
| **配置（CONFIGURE）** | [执行框架（Harnesses）](docs/harnesses/README.md) | DirectLLM, OpenCode, OpenClaw, ZeroClaw, Pi, DeepSeek, SWE-Agent, Terminus2, AlphaApollo, Bio & Robotics |
| | [组件（Components）](docs/concepts/evaluation-axes.md) | **工具**（全量 / 过滤） · **技能**（数学 / 通用） · **记忆**（单样本内 / 跨样本 / 跨任务） |
| | [环境（Environments）](docs/architecture/sandboxes.md) | Local、rootless Podman、Docker、ROCK、Harbor · 任意兼容 OpenAI 接口的模型端点 |
| **运行（RUN）** | [基准测试（Benchmarks）](docs/benchmarks/README.md) | **任务套件与适配器：** 数学与问答（AIME, GPQA, HLE, IMO, MMMU-Pro） · 软件工程与系统（SWE-bench, TB2, Harbor 适配器, KVStore）<br>算法与算子（ALE-Bench, Frontier-CS, FlashInfer, SkyDiscover 适配器, Math Opt） · [Bio](extensions/bio/README.md) & [Robotics](extensions/robotics/README.md) |
| | [执行控制（Execution）](docs/configuration/README.md) | CLI / YAML、Python API、[可视化看板（Dashboard）](docs/workspaces/dashboard.md) · 采样、预算、并发、断点续跑 |
| **测量（MEASURE）** | [评分（Scoring）](docs/architecture/scoring-and-results.md) | 精确匹配、数值、符号、LLM 裁判、官方验证器、连续指标（`score_status` 有效性校验） |
| | [分析（Analysis）](docs/analysis/saved-run-analysis.md#built-in-measurements) | 准确率、Pass@k、Avg@k、token 消耗、耗时、工具调用后熵、LLM 动作/失败标签、离线 `rescore()` |
| **扩展（EXTEND）** | [插件（Plugins）](docs/architecture/registries.md) | 基准测试、执行框架、沙箱、评分器、观测与无参考指标、扩展配套 Wheel 包 |

<details>
<summary>运行时说明与基准发现</summary>

- 运行 `alphadiana list-benchmarks` 可列出当前安装环境中所有已激活的基准套件（包括已安装的 Bio/Robotics 扩展包）。
- 对比不同运行时，请务必核对 `score_status` 以及计划样本数与有效样本数，确保评分器、隔离环境与预算设置一致。
- 计算工具调用后熵（post-tool entropy）需要捕获带有工具反馈归因的 token 概率；动作/失败标注需要显式启用分析模型（`--judge` / `judge=True`）。

</details>

## 快速开始

### 1. 安装

AlphaDiana **0.2.4** 构建于 [**AlphaCore**](https://github.com/tmlr-group/AlphaCore)（`>=0.1.4,<0.2`）及其评测 CLI（`alphacore-cli[evaluation]>=0.2.0,<0.3`）之上。由于第一方包通过 GitHub 仓库而非公共 PyPI 分发（PyPI 上同名的 `alphacore` 为无关项目，无法满足此依赖），请在干净的 Python 3.12 Conda 环境中先从 GitHub 安装 `alphacore` 与 `alphacore-cli[evaluation]`，再安装 AlphaDiana：

```bash
conda create -n alphadiana python=3.12 -y
conda activate alphadiana
python -m pip install --upgrade pip

# 先从 GitHub 安装 AlphaCore 及其评测 CLI
python -m pip install \
  "alphacore @ git+https://github.com/tmlr-group/AlphaCore.git" \
  "alphacore-cli[evaluation] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/cli"

# 再安装 AlphaDiana（包含 CLI、分析与图表导出、基准测试及智能体依赖）
git clone https://github.com/tmlr-group/AlphaDiana.git
cd AlphaDiana
python -m pip install -e ".[cli,analysis,benchmarks,agents]"
python -m pip check
```

更多可选功能组合（`dashboard`、`workspace`、`bio`、`robotics`、`apollo`）以及可选的离线/发布 wheelhouse 安装路径，请参阅[安装指南](docs/getting-started/installation.md#install-the-package)。

> 想先做一次零凭证验证？请运行[离线快速开始](docs/getting-started/offline-quick-start.md)（`python -I examples/evaluate_local.py`）。

### 2. 配置模型端点

```bash
export OPENAI_BASE_URL="https://your-provider.example/v1"
export OPENAI_API_KEY="your-api-key"
export OPENAI_MODEL_NAME="Qwen/Qwen3.5-27B"
```

### 3. 通过 CLI 或 Python API 运行并分析

#### CLI

校验实验配置、执行评测，并导出测量指标与图表（容器化运行请参阅 [OpenCode Podman 配置](docs/getting-started/python-api.md#run-opencode-on-three-aime-tasks)）：

```bash
alphadiana validate configs/examples/aime2026_opencode.yaml
alphadiana compute configs/examples/aime2026_opencode.yaml
alphadiana analyzer results/aime_opencode_cli.jsonl --output-dir figures/aime_opencode_cli
```

#### Python API

组合智能体、数据集与评分器，运行评测并分析已保存的产物：

![AlphaDiana 函数式接口](docs/assets/alphadiana-interface.png)

*组件组合与分析工作流。使用下方示例。*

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
<summary>离线重新打开、重评分并添加 LLM 动作/失败标注</summary>

```python
import alphadiana as ad
from alphadiana.results.artifacts import Artifacts

# Reopen and rescore without re-running the agent
saved = Artifacts("results/aime_demo.jsonl")
rescored = saved.rescore(ad.scorer.create("numeric", tolerance=1e-6))

# Optional LLM action & failure annotations (uses ANALYSIS_BASE_URL / ANALYSIS_API_KEY / ANALYSIS_MODEL)
ad.analyzer(saved, judge=True).export("figures/aime_demo_annotated")
```

对应的 CLI 命令与容器快照回放请参阅[完整 Python API 指南](docs/getting-started/python-api.md#reopen-and-rescore)。关于插件与各项测量指标，请参阅[已保存运行分析](docs/analysis/saved-run-analysis.md)。

</details>

## 文档与架构

AlphaDiana 通过四个阶段连接实验配置、执行与分析：

1. **配置（Configure）：** 绑定任务、模型与执行框架、沙箱、评分器与预算。
2. **执行与评分（Execute & score）：** 运行器管理会话与执行框架；评分器评估答案。
3. **保存证据（Save evidence）：** 持久化保存规范化 JSONL 记录、`score_status`、轨迹、用量与产物。
4. **分析与导出（Analyze & export）：** 重新打开历史运行记录，对比配置、审查行为并导出表格/图表。

![AlphaDiana 系统架构](docs/assets/alphadiana-system.png)

*运行器管理会话与执行框架；持久化证据贯通执行、评分与离线分析。* [架构文档 →](docs/architecture/README.md)

| 我想要…… | 从这里开始 |
|---|---|
| **运行**实验 | [安装指南](docs/getting-started/installation.md)、[快速开始](docs/getting-started/quick-start.md)、[配置说明](docs/configuration/README.md)、[预设配置](configs/README.md) |
| **选择**基准测试或执行框架 | [基准测试](docs/benchmarks/README.md)、[执行框架](docs/harnesses/README.md)、[评测维度](docs/concepts/evaluation-axes.md) |
| **分析**或审查运行结果 | [Python API 与分析](docs/getting-started/python-api.md)、[可视化看板](docs/workspaces/dashboard.md)、[人工复核工作台](docs/workspaces/native-review-workspace.md) |
| **扩展**系统 | [注册表机制](docs/architecture/registries.md)、[贡献指南](docs/contribution/README.md)、[验证流程](docs/development/validation.md) |

## 生态集成

AlphaDiana 构建于 **AlphaCore**（共享运行时、进程/容器、CLI 与 GUI 基础框架）之上，并与同系列系统无缝连接：

- **评测 AlphaApollo 工作流：** 选择 [`apollo` 适配器](docs/harnesses/apollo.md)，将 AlphaApollo 作为被测对象运行，并保留关联的答案与轨迹。
- **向 AlphaHebe 提供证据：** 在经批准的提供方配置下，提供已验证的评测判定（`valid_scored`）、单次 rollout 诊断信息或[原生 token 捕获数据](docs/harnesses/native-capture-api.md)。[公开接口 →](docs/public-interfaces.md)

<details>
<summary>CLI 参考</summary>

| 命令 | 说明 |
|---|---|
| `alphadiana list-benchmarks` | 列出当前安装环境中已注册的基准测试 |
| `alphadiana validate <config.yaml>` | 在运行前于本地校验配置文件 |
| `alphadiana compute <config.yaml>` | 运行任务并写入评分产物（支持 `run` 别名） |
| `alphadiana analyzer <results.jsonl>...` | 以 JSON 格式计算测量指标；添加 `--output-dir` 可导出图表 |
| `alphadiana report <results_dir>` | 从已保存的结果 JSONL 文件打印 Markdown 摘要报告 |

使用 `-o key=value` 覆盖配置值（例如 `-o max_concurrent=4`）。

</details>

<details>
<summary>仓库目录结构</summary>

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

## 引用与致谢

如果本项目对您有所帮助，欢迎引用：

```bibtex
@article{zhou2026alphadiana,
  title   = {{AlphaDiana}: A Measurement System for Agents in Verifiable Reasoning Tasks},
  author  = {Zhanke Zhou and Zongze Li and Weikai Huang and Xuan Li and Chentao Cao and Xiao Feng and Xiangyu Lu and Jinbo Hu and Yi Xie and Nico Pelleriti and Shiyang Liu and Menghan Lu and Max Zimmer and Brando Miranda and Jiangchao Yao and Bo Liu and Sanmi Koyejo and Sebastian Pokutta and Bo Han},
  journal = {arXiv preprint arXiv:2610.20675},
  year    = {2026}
}
```

感谢所有贡献者、合作者，以及 [OpenClaw](https://github.com/openclaw/openclaw)、[ROCK](https://github.com/alibaba/ROCK) 等开源工具背后的社区。

## 相关项目

欢迎了解我们的深度智能体推理系统 [AlphaApollo](https://alphaapollo.org/)（[arXiv](https://arxiv.org/abs/2510.06261)、[GitHub](https://github.com/tmlr-group/AlphaApollo)）。 · [许可证](LICENSE) · [声明](NOTICE.txt)
