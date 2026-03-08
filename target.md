# AlphaDiana: OpenClaw + Qwen3-8B + AIME 2024 跑通计划


## 最终目标


项目目标：我们的目标是构建 AlphaDiana，一个清晰实用的评估系统，用于衡量基础模型和智能体系统在前沿推理基准测试中的表现，尤其侧重于基于 OpenClaw 的评估。


它应该简洁、模块化且易于实现，同时满足评估、可复现性和可扩展性的核心要求。避免不必要的复杂性。


AlphaDiana 应支持以下两个维度的评估：
- 智能体系统：OpenClaw、ZeroClaw 以及未来的智能体系统。所有智能体系统必须指定版本标签以便复现结果。并且智能体系统中可以通过 API 调用集成模型（本地 vLLM 或远程 API）。
- 基准测试：HLE、AIME、MATH、FrontierMath、Terminal Bench、OSWorld 以及类似的推理基准测试


参考资料：
- OpenClaw：https://github.com/openclaw/openclaw
- ROCK：https://github.com/alibaba/ROCK/tree/master/examples/agents/openclaw


## 测试目标
用 OpenClaw agent system（模型 Qwen3-8B），在ROCK的sandbox中，跑通 AIME 2024（`HuggingFaceH4/aime_2024`，30 道题），拿到最终准确率指标。


## 整体架构
```
Qwen3-8B (vLLM, port 8000)
       ▲
       │ OpenAI-compatible API
       │
OpenClaw Gateway (inside ROCK sandbox, port 8080)
       ▲
       │ ROCK Proxy (port 9001)
       │
AlphaDiana Runner
 ├── AIMEBenchmark  →  加载 HuggingFaceH4/aime_2024 (30题)
 ├── OpenClawAgent  →  调用 OpenClaw gateway v1/chat/completions
 ├── NumericScorer  →  比对整数答案 (0-999)
 └── ResultStore    →  写入 JSONL, 生成报告
```




---


## Phase 1: 数据加载与评分验证


**目标**: 确保能正确加载 AIME 2024 数据集，评分逻辑对 AIME 答案格式正确工作。无需外部服务。


**验证点**:
- [ ] 从 `HuggingFaceH4/aime_2024` 加载 30 道题（split="train"）
- [ ] 每道题有 `problem`（题目文本）和 `answer`（3 位数字字符串，如 "210"）
- [ ] `dataset` 路径从 config 传入，不硬编码
- [ ] NumericScorer 正确比对整数答案（"210" vs "210" → correct）
- [ ] NumericScorer 处理 `\boxed{210}` 格式提取
- [ ] ResultStore 写入 JSONL 并可读回
- [ ] ReportGenerator 计算 accuracy 正确


**测试文件**: `tests/test_phase1_data.py`


---


## Phase 2: vLLM 部署 Qwen3-8B 并验证 API 可用


**目标**: 用 vLLM 本地部署 Qwen3-8B，确认 OpenAI-compatible API 可用。
模型已经下载在/hd1/models/models--Qwen--Qwen3-8B


**部署命令**:
```bash
python -m vllm.entrypoints.openai.api_server \
   --model /hd1/models/models--Qwen--Qwen3-8B \
   --port 8000 \
   --tensor-parallel-size 1
```


**验证点**:
- [ ] vLLM 服务启动成功，监听 `http://localhost:8000/v1`
- [ ] 通过 OpenAI SDK 调用 `v1/chat/completions` 返回响应
- [ ] 简单数学 prompt 返回含推理过程的文本
- [ ] token 统计（prompt_tokens, completion_tokens）正确返回


**测试文件**: `tests/test_phase2_vllm.py`


---


## Phase 3: ROCK 环境部署与 Sandbox 验通


**目标**: 部署 ROCK admin + proxy，能创建 sandbox 并在其中执行命令。


**部署步骤**:
```bash
# 1. 启动 Redis
docker run -d -p 6379:6379 redis/redis-stack-server:latest


# 2. 安装 ROCK SDK 并激活虚拟环境
source .venv/bin/activate


# 3. 启动 admin (处理写操作: 创建/销毁 sandbox)
rock admin start --env local-proxy --role admin --port 9000


# 4. 启动 proxy (处理读/运行时操作: 执行命令、代理请求)
rock admin start --env local-proxy --role proxy --port 9001
```


**验证点**:
- [ ] Redis 运行正常 (port 6379)
- [ ] ROCK admin (9000) 和 proxy (9001) 服务可达
- [ ] 通过 ROCK SDK 创建 sandbox 成功（`sandbox.start()`）
- [ ] 切换到 proxy URL 后能在 sandbox 中执行命令


**测试文件**: `tests/test_phase3_rock.py`


---


## Phase 4: 在 ROCK Sandbox 中部署 OpenClaw Gateway


**目标**: 在 ROCK sandbox 内安装 OpenClaw 并启动 gateway，确认可通过 ROCK proxy 调用 OpenAI-compatible API。


**部署步骤**:
1. 配置 `rock_agent_config.yaml`（指向 Phase 2 的 vLLM 服务）:
  ```yaml
  env:
   OPENAI_BASE_URL: "http://<host_ip>:8000/v1"
   OPENAI_API_KEY: "EMPTY"
   OPENAI_MODEL_NAME: "Qwen/Qwen3-8B"
   OPENCLAW_GATEWAY_TOKEN: "OPENCLAW"
  ```
2. `openclaw.json` 中 model provider 指向 vLLM
3. 在 sandbox 中安装并启动:
  ```python
  await sandbox.agent.install()   # npm install -g openclaw@latest
  await sandbox.agent.run("")     # 启动 gateway on port 8080
  ```


**验证点**:
- [ ] OpenClaw gateway 在 sandbox 内的 8080 端口启动
- [ ] 通过 ROCK proxy 调用 `http://localhost:9001/apis/envs/sandbox/v1/sandboxes/<id>/proxy/v1/chat/completions` 返回正常
- [ ] 请求链路: AlphaDiana → ROCK Proxy → OpenClaw Gateway → vLLM (Qwen3-8B)


**测试文件**: `tests/test_phase4_openclaw.py`


---


## Phase 5: OpenClawAgent 单题验证


**目标**: 用 AlphaDiana 的 `OpenClawAgent` 成功解一道 AIME 题目，验证 agent → scorer → result_store 全链路。


**验证点**:
- [ ] `OpenClawAgent.setup()` 正确初始化（api_base, gateway_token, model）
- [ ] `OpenClawAgent.solve(task)` 调用 OpenClaw gateway 返回 `AgentResponse`
- [ ] `raw_output` 包含推理过程文本
- [ ] `_extract_answer()` 从输出中提取答案（`\boxed{}` 或末行）
- [ ] `NumericScorer.score()` 能评分
- [ ] `ResultStore.append()` 保存结果到 JSONL


**测试文件**: `tests/test_phase5_single.py`


---


## Phase 6: 全量 AIME 2024 评估并获取准确率


**目标**: 跑完全部 30 道 AIME 2024 题目，生成最终报告和准确率指标。


**运行命令**:
```bash
alphadiana run configs/examples/openclaw_aime2024.yaml
```


**验证点**:
- [ ] 30 道题全部完成（completed=30, failed=0）
- [ ] 结果写入 `results/openclaw-qwen3-8b-aime2024-001.jsonl`
- [ ] 生成 `RunSummary`，包含 accuracy, mean_score, total_tokens
- [ ] `alphadiana report ./results` 输出 markdown 报告
- [ ] 准确率指标合理（AIME 答案为 0-999 的整数）


**测试文件**: `tests/test_phase6_full.py`


---


## 依赖总览


| 阶段 | 依赖 | 硬件 |
|------|------|------|
| Phase 1 | `datasets`, `pyyaml` | 无 |
| Phase 2 | `vllm`, `openai` | GPU (Qwen3-8B ~16GB) |
| Phase 3 | `rock-sdk`, `docker`, `redis` | 无 |
| Phase 4 | Phase 2 + Phase 3 + `npm` (openclaw) | GPU |
| Phase 5 | Phase 1 + Phase 4 + `openai` | GPU |
| Phase 6 | 全部 | GPU |


## 测试文件对应


| Phase | 测试文件 | 类型 | 需要外部服务 |
|-------|---------|------|------------|
| 1 | `tests/test_phase1_data.py` | 单元测试 | HuggingFace (首次下载) |
| 2 | `tests/test_phase2_vllm.py` | 集成测试 | vLLM 服务 |
| 3 | `tests/test_phase3_rock.py` | 集成测试 | ROCK + Redis + Docker |
| 4 | `tests/test_phase4_openclaw.py` | 集成测试 | ROCK + OpenClaw + vLLM |
| 5 | `tests/test_phase5_single.py` | 集成测试 | ROCK + OpenClaw + vLLM |
| 6 | `tests/test_phase6_full.py` | 端到端测试 | 全部 |