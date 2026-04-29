# GPQA-Diamond Qwen3.5 跨框架轨迹分析讨论

这份记录讨论 DirectLLM、OpenClaw、OpenCode 和 ZeroClaw 在 GPQA-Diamond 上形成的动作生态。分析只读取已经持久化的结果文件，不重新调用模型或框架。

## 动作意图语法

本文固定使用 `A = {plan, reason, tool_use, verify, recover, answer}`。`search/shell/python/browser` 是 `tool_subtype` 注解，而不是新的规范动作；每个事件只归入一个 canonical action。
DirectLLM 是非智能体的直接回答基线，因此只作为退化的 reason/answer 轨迹参与比较。

## 宏观结果

| Harness | Run ID | Expected | Valid-scored |
| --- | --- | ---: | ---: |
| directllm | `phase9_directllm_gpqa_diamond_qwen35_27b_logprobs` | 198 | 198 |
| openclaw | `full_gpqa_v2_openclaw_qwen35_27b_logprobs` | 6 | 197 |
| opencode | `full_gpqa_v2_opencode_qwen35_27b_logprobs` | 1 | 197 |
| zeroclaw | `full_gpqa_v2_zeroclaw_qwen35_27b_logprobs` | 10 | 183 |

- 指标族：`DeltaVerifyShare`, `DeltaToolUseShare`, `AnswerAfterVerificationRate`, `ErrorRecoveryRate`, `PrematureAnswerRate`, `MotifOutcomeLift`, `FailureCostRatio`, `LowEntropyLongCollapseRate`, `ConfidenceInversion`, `PostToolEntropySeparation`, `VerificationConversionRate`, `OperationalTaxAdjustedAccuracy`, `PairedNetGain`, `ScaffoldDominance`
- 轨迹数：791；valid-scored 轨迹数：775

## 指标定义

| Metric | 定义 | 分母/作用域 | 解释方式 |
| --- | --- | --- | --- |
| `DeltaVerifyShare` | `verify` 在正确轨迹动作占比减去其在错误轨迹动作占比。 | 每个 harness 内的 `valid_scored` 且 `correct` 为布尔值的事件序列；动作占比按事件数计算。 | 正值表示正确轨迹更偏向显式核查；负值表示错误轨迹核查占比更高或核查未转化为正确答案。 |
| `DeltaToolUseShare` | `tool_use` 在正确轨迹动作占比减去其在错误轨迹动作占比。 | 同上，只读取 canonical action 为 `tool_use` 的事件。 | 正值表示工具调用更集中在正确轨迹；0 表示没有工具事件或正确/错误占比相同。 |
| `AnswerAfterVerificationRate` | 是否存在先 `verify` 后 `answer` 的动作序列。 | 所有 valid-scored 正确轨迹与错误轨迹分别计算比例。 | 衡量回答是否经过显式核查；报告同时给出正确率差。 |
| `ErrorRecoveryRate` | 是否在失败、错误、超时或截断 observation 后出现 `recover`。 | 所有 valid-scored 正确轨迹与错误轨迹分别计算比例。 | 衡量错误观察后的恢复链路；没有触发样本时比例为 0。 |
| `PrematureAnswerRate` | 首个 `answer` 出现前没有 `verify`。 | 所有 valid-scored 正确轨迹与错误轨迹分别计算比例。 | 衡量未验证先答的模式；由于 DirectLLM 是直接回答基线，该指标会天然偏高。 |
| `MotifOutcomeLift` | `P(correct | motif)` 减去 `P(correct | no motif)`。 | 所有 valid-scored 轨迹；每个 motif 独立计算。 | 正值表示该 motif 与更高正确率相关；不是因果结论。 |
| `FailureCostRatio` | `error_records / valid_scored`。 | 每个 harness 的全部序列与 inventory 中的错误状态记录。 | 衡量可用性成本；运行错误不混入正确/错误行为对比。 |

## 指标分析

### 正确/错误动作占比差

| Harness | Action | Correct share | Incorrect share | Delta |
| --- | --- | ---: | ---: | ---: |
| directllm | `tool_use` | 0.0% | 0.0% | 0.0 pp |
| directllm | `verify` | 0.0% | 0.0% | 0.0 pp |
| openclaw | `tool_use` | 12.1% | 3.6% | +8.5 pp |
| openclaw | `verify` | 20.9% | 25.1% | -4.2 pp |
| opencode | `tool_use` | 16.1% | 8.1% | +8.0 pp |
| opencode | `verify` | 19.9% | 19.6% | +0.3 pp |
| zeroclaw | `tool_use` | 0.0% | 0.0% | 0.0 pp |
| zeroclaw | `verify` | 5.0% | 5.8% | -0.8 pp |

### Motif 正确/错误轨迹发生率

| Metric | Motif | Correct rate | Incorrect rate | Delta | N(correct/incorrect) |
| --- | --- | ---: | ---: | ---: | ---: |
| `AnswerAfterVerificationRate` | `answer_after_verification` | 14.6% | 3.1% | +11.5 pp | 583/192 |
| `ErrorRecoveryRate` | `error_recovery` | 0.0% | 0.0% | 0.0 pp | 583/192 |
| `PrematureAnswerRate` | `premature_answer` | 99.8% | 94.8% | +5.0 pp | 583/192 |
| `tool_grounded_reasoning` | `tool_grounded_reasoning` | 18.0% | 5.7% | +12.3 pp | 583/192 |
| `budget_collapse` | `budget_collapse` | 0.0% | 0.0% | 0.0 pp | 583/192 |

### Motif outcome lift

| Motif | P(correct | motif) | P(correct | no motif) | Lift | N(with/without) |
| --- | ---: | ---: | ---: | ---: |
| `answer_after_verification` | 93.4% | 72.8% | +20.6 pp | 91/684 |
| `error_recovery` | 0.0% | 75.2% | -75.2 pp | 0/775 |
| `premature_answer` | 76.2% | 9.1% | +67.1 pp | 764/11 |
| `tool_grounded_reasoning` | 90.5% | 72.5% | +18.0 pp | 116/659 |
| `budget_collapse` | 0.0% | 75.2% | -75.2 pp | 0/775 |

### Failure-cost / readiness

| Harness | Valid-scored | Error records | FailureCostRatio | Error breakdown |
| --- | ---: | ---: | ---: | --- |
| directllm | 198 | 0 | 0.0% | agent_error=0, provider_error=0, runtime_error=0, scorer_error=0 |
| openclaw | 197 | 0 | 0.0% | agent_error=0, provider_error=0, runtime_error=0, scorer_error=0 |
| opencode | 197 | 1 | 0.5% | agent_error=1, provider_error=0, runtime_error=0, scorer_error=0 |
| zeroclaw | 183 | 15 | 8.2% | agent_error=0, provider_error=0, runtime_error=15, scorer_error=0 |

### 诊断性 pooled action distribution

这张表跨 harness 汇总所有序列，只用于检查动作生态的总体形状，不作为 headline 行为结论。

| Action | Events | Share |
| --- | ---: | ---: |
| `plan` | 431 | 8.0% |
| `reason` | 3065 | 57.2% |
| `tool_use` | 213 | 4.0% |
| `verify` | 510 | 9.5% |
| `recover` | 71 | 1.3% |
| `answer` | 1071 | 20.0% |

### 解读要点

- `DeltaToolUseShare` 最大的是 `openclaw`（+8.5 pp），说明工具使用在该 harness 的正确轨迹中更集中。
- `DeltaVerifyShare` 范围从 `openclaw` 的 -4.2 pp 到 `opencode` 的 +0.3 pp；负值不表示没有验证，而是错误轨迹中的验证占比更高或验证未带来正确答案。
- `tool_grounded_reasoning` 在正确轨迹中的发生率为 18.0%，错误轨迹为 5.7%，差值 +12.3 pp，是当前 motif rate 中最强的正向差异。
- `AnswerAfterVerificationRate` 的正确/错误差为 +11.5 pp，提示“先验证再回答”与正确结果正相关。
- `PrematureAnswerRate` 接近饱和（正确 99.8%，错误 94.8%），主要反映直接回答基线和多数轨迹都会产生未验证首答；它更适合做风险提示，而不是单独解释正确率。
- `MotifOutcomeLift` 最大的可比较 motif 是 `premature_answer`（+67.1 pp，with/without=764/11）。这是相关性证据，不应解读成因果提升。
- `FailureCostRatio` 最高的是 `zeroclaw`（8.2%，15 个错误记录），因此 readiness 成本主要来自该 harness；这些错误没有混入 valid-scored 行为对比。

## analyze_tools measurement insights

这些指标来自 `analyze_tools/data/measurement_summary.json`，补充 entropy、tool-boundary state shift、verification conversion、operational tax、paired gain 和 scaffold dominance。

| Insight | Metric | Key value | Interpretation |
| --- | --- | ---: | --- |
| Low-entropy long collapse | `LowEntropyLongCollapseRate` | 100.0% wrong, n=32 | 低 entropy 只有和长输出同时出现时才是 collapse 风险信号。 |
| Confidence inversion | `ConfidenceInversion` | +84.8 pp at entropy <= 0.093 | 最低 entropy 子集反而更容易错，说明不是普通 confidence calibration。 |
| Post-tool state shift | `PostToolEntropySeparation` | +0.286 at `after_tool_3+` | 工具结果后正确/错误轨迹的 entropy 才明显分叉。 |
| Verification conversion | `VerificationConversionRate` | +17.4 pp for `openclaw` | 只看 verify rate 不够，要看 verify 是否在 answer 前并触发后续动作变化。 |
| Operational tax | `OperationalTaxAdjustedAccuracy` | best deployable `directllm` 80.3%; max tax `zeroclaw` 18.7% | scaffold 收益必须同时扣除非 valid 的系统成本。 |
| Paired rescue/regression | `PairedNetGain` | `zeroclaw` +2 | agent harness 会 rescue 也会 regression，不能只报 aggregate accuracy。 |
| Scaffold dominance | `ScaffoldDominance` | JSD 0.510 for `openclaw` vs `zeroclaw` | 跨 harness accuracy 先要报告 action-space distance。 |

## 微观案例

- `directllm` / `gpqa_0`: score=valid_scored, correct=True, motifs=premature_answer. D
- `directllm` / `gpqa_10`: score=valid_scored, correct=False, motifs=premature_answer. A
- `openclaw` / `gpqa_10`: score=valid_scored, correct=True, motifs=verification_circuit, premature_answer, tool_grounded_reasoning. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
- `openclaw` / `gpqa_111`: score=valid_scored, correct=False, motifs=verification_circuit, premature_answer, tool_grounded_reasoning. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
- `opencode` / `gpqa_50`: score=valid_scored, correct=True, motifs=verification_circuit, premature_answer, tool_grounded_reasoning. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
- `opencode` / `gpqa_10`: score=valid_scored, correct=False, motifs=verification_circuit, premature_answer, tool_grounded_reasoning. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
- `zeroclaw` / `gpqa_80`: score=valid_scored, correct=True, motifs=premature_answer. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
- `zeroclaw` / `gpqa_111`: score=valid_scored, correct=False, motifs=premature_answer. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod

## 注意事项

- `results/bkp_gpqa_20260425/` 下的备份产物已排除。
- 除非存在重复独立样本，否则不声称 `pass^k`。
- 正确/错误行为差异只在 `valid_scored` 记录上计算；运行错误单独作为 failure-cost 与 readiness 证据。

## 输出文件

- `action_events`: `results/phase14_gpqa_trajectory_analysis/action_events.csv`
- `case_studies`: `results/phase14_gpqa_trajectory_analysis/case_studies.json`
- `chinese_discussion`: `results/phase14_gpqa_trajectory_analysis/gpqa_trajectory_discussion_zh.md`
- `corpus_inventory`: `results/phase14_gpqa_trajectory_analysis/corpus_inventory.json`
- `latex_appendix`: `results/phase14_gpqa_trajectory_analysis/gpqa_trajectory_appendix.tex`
- `trajectory_metrics`: `results/phase14_gpqa_trajectory_analysis/trajectory_metrics.json`
