# GPQA-Diamond Qwen3.5 跨框架轨迹分析讨论

这份记录讨论 DirectLLM、OpenClaw、OpenCode 和 ZeroClaw 在 GPQA-Diamond 上形成的动作生态。分析只读取已经持久化的结果文件，不重新调用模型或框架。

## 动作意图语法

本文固定使用 `A = {plan, reason, tool_use, verify, recover, answer}`。`search/shell/python/browser` 是 `tool_subtype` 注解，而不是新的规范动作；每个事件只归入一个 canonical action。
DirectLLM 是非智能体的直接回答基线，因此只作为退化的 reason/answer 轨迹参与比较。

## 宏观结果

| Harness | Run ID | Expected | Valid-scored |
| --- | --- | ---: | ---: |
| directllm | `phase9_directllm_gpqa_diamond_qwen35_27b_logprobs` | 198 | 198 |
| openclaw | `full_gpqa_v2_openclaw_qwen35_27b_logprobs` | 198 | 198 |
| opencode | `full_gpqa_v2_opencode_qwen35_27b_logprobs` | 198 | 193 |
| zeroclaw | `full_gpqa_v2_zeroclaw_qwen35_27b_logprobs` | 198 | 182 |

- 指标族：`DeltaVerifyShare`, `DeltaToolUseShare`, `AnswerAfterVerificationRate`, `ErrorRecoveryRate`, `PrematureAnswerRate`, `MotifOutcomeLift`, `FailureCostRatio`
- 轨迹数：792；valid-scored 轨迹数：771

## 微观案例

- `directllm` / `gpqa_0`: score=valid_scored, correct=True, motifs=premature_answer. D
- `directllm` / `gpqa_10`: score=valid_scored, correct=False, motifs=premature_answer. A
- `openclaw` / `gpqa_10`: score=valid_scored, correct=True, motifs=verification_circuit, premature_answer, tool_grounded_reasoning. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
- `openclaw` / `gpqa_59`: score=valid_scored, correct=False, motifs=premature_answer. You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod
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
