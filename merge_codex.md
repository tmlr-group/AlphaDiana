# codex-dev 分支改进吸收记录

本文档记录从 `codex-dev` 分支吸收到 `opus4.6` 分支的改进，以及保留不变的部分。

## 吸收的改进

### 1. AgentResponse 扩展字段 — `alphadiana/agent/base.py`

新增 10 个可观测性字段，用于部署追踪、调试和产物管理：

| 字段 | 类型 | 用途 |
|------|------|------|
| `reasoning_trajectory` | `list[dict]` | 独立存储 CoT/推理链 |
| `request_messages` | `list[dict]` | 完整请求记录，方便 replay |
| `response_json` | `dict` | 原始 API 响应 |
| `sandbox_id` | `str` | ROCK 沙箱标识 |
| `gateway_url` | `str` | OpenClaw gateway 端点 |
| `artifact_manifest` | `dict` | 产物清单 |
| `gateway_log_excerpt` | `str` | gateway 日志摘要 |
| `workspace_snapshot_paths` | `list[str]` | workspace 文件路径 |
| `workspace_file_contents` | `dict[str, str]` | workspace 文件内容 |
| `sandbox_metadata` | `dict` | 沙箱运行时元数据 |

### 2. ResultStore 增强 — `alphadiana/results/result_store.py`

- **`append_error()`**: 新方法，记录失败任务的错误信息和部分 response，不再丢失失败数据
- **`_persist_artifacts()`**: 将 gateway log、response JSON、request messages、sandbox metadata、workspace 文件写入 `artifacts/{task_id}/` 子目录
- **UTF-8 编码**: 所有文件 I/O 显式指定 `encoding="utf-8"`
- **扩展记录 schema**: 新增 `task_metadata`, `reasoning_trajectory`, `request_messages`, `response_json`, `sandbox_id`, `gateway_url`, `artifact_manifest` 等字段

### 3. Report 准确率修正 — `alphadiana/results/report.py`

- **之前**: `accuracy = correct / total`（基础设施错误也被算作错误答案，低估准确率）
- **现在**: `accuracy = correct / completed`（只用成功完成的任务计算，排除基础设施错误）
- **Per-category**: 同时检查 `task_metadata.category` 和 `metadata.category`

### 4. Runner 错误恢复 — `alphadiana/runner/runner.py`

- **`_build_error_info()`**: 将异常转为可序列化的 dict（含 error_type, request_payload, response_body）
- **`solve_fn` 异常捕获**: 失败任务通过 `append_error()` 持久化，不再丢失
- **`time.monotonic()`**: 替代 `time.time()` 用于计时（更精确，不受系统时钟调整影响）
- **Sandbox metadata 传播**: 自动将 sandbox metadata 和 sandbox_id 写入 response
- **Artifact 收集**: 失败时也尝试从 runtime_manager 收集 gateway log 和 workspace 快照

### 5. OpenClaw Agent 增强 — `alphadiana/agent/openclaw.py`

- **httpx 替代 openai SDK**: 使用 `httpx.Client` 发送 HTTP 请求，更底层更可控
- **重试机制**: 最多 `max_attempts`（默认 3）次重试，指数退避
- **多格式响应解析**: `_extract_raw_output_from_payload()` 兼容 choices/delta/output_text/message 等多种 gateway 返回格式
- **reasoning trajectory 提取**: `_extract_reasoning_trajectory_from_payload()` 从 payload 中提取推理链
- **动态 bootstrap 支持**: 集成 `OpenClawRuntimeManager`，支持自动在 ROCK 沙箱中启动 OpenClaw gateway
- **保留 opus4.6 原有能力**:
  - `_parse_openclaw_session()`: 解析 ROCK 沙箱中的 OpenClaw session JSONL 文件（codex-dev 没有此功能）
  - `_extract_answer()`: 支持 `\boxed{}`、`"Answer: <value>"`、数字提取多种模式（codex-dev 只有 `\boxed{}` + 最后一行）

### 6. OpenClawRuntimeManager — `alphadiana/agent/openclaw_runtime.py`（新文件）

从 codex-dev 完整引入的运行时管理器：

- **`ensure_ready(sandbox)`**: 幂等操作，在 ROCK 沙箱中启动 OpenClaw gateway
  - 上传 `openclaw.json` 到沙箱
  - 生成 ROCK agent config 并通过 SDK 安装
  - 探测 `/v1/models` 端点等待 gateway 就绪
  - 发送 warmup 请求确认 chat completions 可用
- **`collect_artifacts(sandbox)`**: 收集 gateway 日志（最近 400 行）、workspace 文件树、沙箱元数据
- **`runtime_info(sandbox)`**: 返回 api_base、gateway_url 等连接信息

### 7. ROCK Sandbox SDK 集成 — `alphadiana/sandbox/rock.py`

从简单的 REST HTTP 包装升级为完整的 ROCK SDK 集成：

- **官方 SDK**: 使用 `rock.sdk.sandbox.client.Sandbox` 替代手写 HTTP 请求
- **Async/sync 兼容**: `_run_async()` 处理嵌套事件循环，通过线程运行协程
- **方法兼容层**: `_SandboxSessionRunner` 适配多种 SDK 版本的 API 差异
- **资源配置降级**: 请求的内存/CPU 不可用时自动尝试更小的 profile
- **Profile 缓存**: 成功的资源配置被缓存，下次直接使用
- **会话就绪等待**: `_wait_for_session_ready()` 轮询直到 bash session 可用
- **文件操作**: `read_text()`, `read_text_range()`, `upload()` 支持多种 SDK 方法
- **Agent 操作**: `install_agent()`, `run_agent()` 封装 ROCK agent SDK
- **命令历史**: 记录所有执行过的命令用于调试

### 8. SandboxSession 基类增强 — `alphadiana/sandbox/base.py`

- **`metadata()`**: 新增方法，返回 session 元数据（子类可覆盖）
- **`read_text()`**: 新增方法，默认基于 `download()` + UTF-8 解码

### 9. 测试进度输出 — `tests/conftest.py`（新文件）

- 文件级别进度显示: `[n/total] Running tests/test_xxx.py`
- 每个 test 的状态输出: `PASSED/FAILED/SKIPPED test_name`
- 过滤 ROCK SDK 弃用警告

### 10. Schema 补充 — `configs/schema.yaml`

新增配置项文档：
- Agent: `gateway_token`, `rock_agent_config_path`, `openclaw_config_path`, `max_attempts`
- Sandbox (ROCK): `admin_base_url`, `proxy_base_url`, `memory`, `cpus`, `startup_timeout`, `auto_clear_seconds`, `start_retries`

### 11. 依赖更新 — `pyproject.toml`

- 新增 `httpx>=0.24` 到 agents 和 all 可选依赖组

---

## 保留不变的部分（opus4.6 已做得好）

| 项目 | 说明 |
|------|------|
| **OpenClaw session JSONL 解析** | `_parse_openclaw_session()` 完整解析 thinking/toolCall/toolResult 块，codex-dev 没有此功能 |
| **Answer 提取** | 支持 `\boxed{}`、`"Answer: <value>"`、`"the answer is <value>"` + 数字提取，比 codex-dev 更完整 |
| **pyproject.toml build backend** | 使用正确的 `setuptools.build_meta`，codex-dev 使用了 broken 的 `_legacy:_Backend` |
| **Agent 命名** | 保持 `direct_llm`（codex-dev 仍用 `zeroclaw`） |
| **Scorer 实现** | numeric、exact_match、llm_judge 三个 scorer 两边一致 |
| **Config + Validator** | 一致 |
| **CLI** | 一致 |
| **Benchmark 数据加载** | 一致 |

## 未吸收的部分

| 项目 | 原因 |
|------|------|
| `dev/` 目录脚本 | `mock_openai_tool_backend.py`、`run_bench.py`、`run_openclaw_live_demo.py` 是开发/演示工具，非核心 |
| ZeroClaw 命名 | 已改为更清晰的 `direct_llm` |
| codex-dev 的 `.gitignore` | 当前 .gitignore 已够用 |

---

## 测试结果

所有 88 个非集成测试通过:

```
tests/test_config.py       - 15 passed
tests/test_phase1_data.py  - 19 passed
tests/test_results.py      - 10 passed
tests/test_runner.py       -  7 passed
tests/test_scorers.py      - 18 passed
+ phase 2/3/4/5/6 (deselected, require external services)
```
