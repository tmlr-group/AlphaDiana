# AlphaDiana Pipeline Review

## 总体评价

整体来看，代码**确实实现了核心idea**：一个模块化的 evaluation 框架，用于评估 OpenClaw 等 agent system 在 reasoning benchmark 上的性能，并支持 sandbox 环境运行。架构清晰，关注点分离做得不错。

## 架构匹配度：Idea vs 实现

| Idea 要素 | 实现情况 |
|---|---|
| Evaluation框架 | 完整实现，YAML配置驱动，CLI入口 |
| 评估OpenClaw agent | `OpenClawAgent` 通过 OpenAI-compatible API 与 OpenClaw gateway 通信 |
| Reasoning benchmarks | 6个benchmark：AIME, MATH, HLE, FrontierMath, TerminalBench, OSWorld |
| Sandbox环境 | 3种sandbox实现：Local, ROCK, Boxlite |
| Agent在sandbox中运行 | OpenClaw gateway 部署在 ROCK sandbox 中，通过proxy访问 |

## 做得好的地方

1. **Registry模式** — Agent/Benchmark/Sandbox/Scorer 都通过装饰器注册，扩展新组件只需加一个文件
2. **配置驱动** — 一个YAML文件定义整个实验，支持validate命令预检
3. **Scorer多样性** — ExactMatch / Numeric / LLMJudge 覆盖了不同题型
4. **结果持久化** — JSONL append-only，不会因中途失败丢失已完成的结果
5. **测试分阶段** — 6个phase从数据加载到端到端，逐层验证

## 需要关注的问题

### 1. OpenClawAgent 只是做了一次普通的 chat completion API 调用

`openclaw.py` 中的 `solve()` 方法只是发一条 user message、拿一个 assistant response，跟 `ZeroClawAgent` 本质上没有区别。

OpenClaw 作为 agent system，其核心价值在于**多轮推理、工具调用（code interpreter、web search 等）、自我反思**等 agentic 行为。这些行为应该发生在 OpenClaw gateway 内部：

```
AlphaDiana (评估框架)
   → 发一个 problem 给 OpenClaw gateway (HTTP API)
       → OpenClaw 内部: 多轮思考、调用工具、执行代码...
       → 返回最终答案
   ← 拿到 response
```

当前 `openclaw.py` 只做一次 API 调用**在设计上可以说得通**——前提是 OpenClaw gateway 在收到请求后，内部会自主完成所有 agentic 操作，最终通过同一个 response 返回结果。

但存在以下问题：

- **看不到 agent trajectory** — 只记录了 `[system, user, assistant]` 三条消息。OpenClaw 内部的多轮推理、工具调用历史完全丢失了。如果 OpenClaw API 能返回中间步骤（如 `steps` 字段），应该记录下来。
- **跟 ZeroClaw 没有本质区别** — 如果 OpenClaw gateway 只是把请求转发给底层 LLM（如 Qwen3-8B）而没有 agentic orchestration，那评估的其实只是 LLM 本身，不是 agent system。
- **Sandbox session 完全没用到** — `solve()` 接收 `sandbox` 参数但忽略了它。OpenClaw 自己的 sandbox 是通过 `openclaw_deploy/` 预先部署的，跟 Runner 创建的 per-task session 没有关系。
- **`max_tokens` 可能不够** — Agent system 通常需要很长的 output（多轮思考 + 工具调用），8192 token 可能不够。如果 OpenClaw 是 streaming 返回 agentic 过程，当前的非 streaming 调用方式可能会 timeout。

**关键问题：OpenClaw gateway 在收到一个 chat completion 请求时，到底做了什么？**
- 如果它只是 proxy 到底层 LLM → 那评估的是 LLM，不是 agent system
- 如果它在内部做了 agentic orchestration（多轮、工具调用等）→ 那当前实现基本可行，但需要想办法拿到中间 trajectory

### 2. Sandbox 与 Agent 的耦合问题

`OpenClawAgent.solve()` 中，sandbox session 被传入但没有被使用。OpenClaw agent 实际上是通过 HTTP API (ROCK proxy) 与 OpenClaw gateway 通信的，sandbox session 的 `execute()`/`upload()`/`download()` 能力并没有在 agent solve 逻辑中使用。这意味着：

- OpenClaw gateway 的部署（`openclaw_deploy/`）和评估流程是**分离的**，不是自动化的
- Runner 中 `create_session()` 为每个 task 创建 session，但 OpenClaw agent 可能并不需要 per-task session

### 3. 并发安全性

`TaskDispatcher` 使用 `ThreadPoolExecutor`，但如果多个 task 共享同一个 sandbox session 或 agent 实例，可能存在并发问题。需确认 agent 和 sandbox 是否线程安全。

### 4. 错误恢复 / 断点续跑

目前没有断点续跑机制。如果评估到第 20/30 个 task 时中断，需要从头重新跑。可以考虑在 `run()` 中检查 ResultStore 中已完成的 task_id 并跳过。

### 5. `\boxed{}` 提取逻辑重复

`OpenClawAgent`、`ZeroClawAgent`、`ExactMatchScorer`、`NumericScorer` 中都有 `\boxed{}` 提取逻辑。应抽到 `utils/` 中统一使用。

### 6. ConfigValidator 对 sandbox 的要求不够

Validator 只要求 `terminal_bench` 和 `osworld` 必须有 sandbox，但 OpenClaw agent 也依赖 ROCK sandbox（通过 proxy URL 访问 gateway）。这个依赖关系没有在 validator 中体现。

### 7. 缺少 timeout 和资源限制

Agent `solve()` 没有 timeout 控制。如果一个 task 的 LLM 调用 hang 住，整个 pipeline 会被阻塞。

## 建议优先级

| 优先级 | 改进项 |
|---|---|
| P0 | 确认 OpenClaw gateway 内部是否真正做了 agentic orchestration，否则评估的不是 agent system |
| P0 | 添加 per-task timeout（防止 hang） |
| P0 | 断点续跑支持（跳过已完成 task） |
| P1 | 捕获 OpenClaw 内部的 agentic trajectory（中间推理步骤、工具调用记录） |
| P1 | `\boxed{}` 提取逻辑去重，移到 utils |
| P1 | 明确 OpenClaw agent 与 sandbox 的关系，自动化 gateway 部署或至少在 config 中关联 |
| P2 | 并发场景下的线程安全检查 |
| P2 | 增加更详细的进度日志（当前完成数 / 总数） |
