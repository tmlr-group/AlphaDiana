# Model-Harness Behavior Insights

This report mines persisted AlphaDiana result artifacts only. It does not launch live model, benchmark, provider, or agent runtimes.

## Denominator Ledger

| Corpus | Benchmark | Harness | Status | Selected | Valid-scored | Errors | Missing | Public ref |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| gpqa-openclaw-v2 | gpqa | openclaw | validated_records | 198 | 198 | 0 | 0 | results/full_gpqa_v2_openclaw_qwen35_27b_logprobs |
| gpqa-opencode-v2 | gpqa | opencode | validated_records | 198 | 198 | 0 | 0 | results/full_gpqa_v2_opencode_qwen35_27b_logprobs |
| gpqa-zeroclaw-v2 | gpqa | zeroclaw | validated_records | 198 | 191 | 7 | 0 | results/full_gpqa_v2_zeroclaw_qwen35_27b_logprobs |
| hf-alphadiana-benchmark-results | unknown | unknown | unavailable | 0 | 0 | 0 | 0 | T-MARS/alphadiana-benchmark-results |

## Falsifier-Backed Mechanism Claims

### Low-Entropy Long Collapse

- Claim ID: `low_entropy_long_collapse`
- Old story: Lower entropy is a monotone confidence proxy.
- Falsifier: Is the lowest-entropy long-output stratum higher risk than higher-entropy or shorter strata?
- Measurement: LowEntropyLongCollapseRate
- Denominator: GPQA validated_records rows with token-count and entropy strata
- Result: `{"bucket": "low_entropy_long", "entropy_threshold_q25": 0.1465349681999294, "median_entropy": 0.030681208519316723, "median_tokens": 41742.0, "n": 32, "token_threshold_q75": 5348.0, "wrong_rate": 1.0}`
- Case anchors: none
- Interpretation: Entropy is interpreted jointly with length; low entropy alone is not treated as confidence.
- Caveat: none

### Model-Harness Composite

- Claim ID: `model_harness_composite`
- Old story: Same-model benchmark scores compare the base model in isolation.
- Falsifier: If scores are model-only, do same-model harnesses preserve similar action-space support and deployment tax?
- Measurement: ScaffoldDominance + OperationalTaxAdjustedAccuracy
- Denominator: GPQA validated_records rows with action-space distance and operational tax fields
- Result: `{"action_space_distance": [{"action_support_overlap": 0.3333333333333333, "canonical_action_jsd": 0.3979026297936963, "harness_a": "directllm", "harness_b": "openclaw", "support_a": "answer reason", "support_b": "answer plan reason recover tool_use verify"}, {"action_support_overlap": 0.4, "canonical_action_jsd": 0.26441154858507476, "harness_a": "directllm", "harness_b": "opencode", "support_a": "answer reason", "support_b": "answer plan reason tool_use verify"}, {"action_support_overlap": 0.5, "canonical_action_jsd": 0.2185750886325109, "harness_a": "directllm", "harness_b": "zeroclaw", "support_a": "answer reason", "support_b": "answer plan reason verify"}, {"action_support_overlap": 0.8333333333333334, "canonical_action_jsd": 0.11839396313473322, "harness_a": "openclaw", "harness_b": "opencode", "support_a": "answer plan reason recover tool_use verify", "support_b": "answer plan reason tool_use verify"}, {"action_support_overlap": 0.6666666666666666, "canonical_action_jsd": 0.5101871867294452, "harness_a": "openclaw", "harness_b": "zeroclaw", "support_a": "answer plan reason recover tool_use verify", "support_b": "answer plan reason verify"}, {"action_support_overlap": 0.8, "canonical_action_jsd": 0.26356824975092463, "harness_a": "opencode", "harness_b": "zeroclaw", "support_a": "answer plan reason tool_use verify", "support_b": "answer plan reason verify"}], "operational_tax": [{"behavioral_accuracy": 0.803030303030303, "correct": 159, "deployable_accuracy": 0.803030303030303, "error_records": 0, "expected_samples": 198, "harness": "directllm", "operational_tax": 0.0, "task_records": 198, "valid_scored": 198}, {"behavioral_accuracy": 0.6728395061728395, "correct": 109, "deployable_accuracy": 0.5505050505050505, "error_records": 36, "expected_samples": 198, "harness": "openclaw", "operational_tax": 0.18181818181818182, "task_records": 198, "valid_scored": 162}, {"behavioral_accuracy": 0.7360406091370558, "correct": 145, "deployable_accuracy": 0.7323232323232324, "error_records": 1, "expected_samples": 198, "harness": "opencode", "operational_tax": 0.005050505050505051, "task_records": 198, "valid_scored": 197}, {"behavioral_accuracy": 0.8074534161490683, "correct": 130, "deployable_accuracy": 0.6565656565656566, "error_records": 37, "expected_samples": 198, "harness": "zeroclaw", "operational_tax": 0.18686868686868688, "task_records": 198, "valid_scored": 161}]}`
- Case anchors: none
- Interpretation: Cross-harness outcomes are interpreted as model-harness composite behavior only after action-space distance and deployment tax fields are present.
- Caveat: none

### Operational Tax

- Claim ID: `operational_tax`
- Old story: Valid-scored behavioral accuracy is the deployed score.
- Falsifier: Does deployable accuracy differ from behavioral accuracy once non-valid samples enter the denominator?
- Measurement: OperationalTaxAdjustedAccuracy
- Denominator: GPQA validated_records rows with expected, valid_scored, and error denominators
- Result: `{"by_harness": [{"behavioral_accuracy": 0.803030303030303, "correct": 159, "deployable_accuracy": 0.803030303030303, "error_records": 0, "expected_samples": 198, "harness": "directllm", "operational_tax": 0.0, "task_records": 198, "valid_scored": 198}, {"behavioral_accuracy": 0.6728395061728395, "correct": 109, "deployable_accuracy": 0.5505050505050505, "error_records": 36, "expected_samples": 198, "harness": "openclaw", "operational_tax": 0.18181818181818182, "task_records": 198, "valid_scored": 162}, {"behavioral_accuracy": 0.7360406091370558, "correct": 145, "deployable_accuracy": 0.7323232323232324, "error_records": 1, "expected_samples": 198, "harness": "opencode", "operational_tax": 0.005050505050505051, "task_records": 198, "valid_scored": 197}, {"behavioral_accuracy": 0.8074534161490683, "correct": 130, "deployable_accuracy": 0.6565656565656566, "error_records": 37, "expected_samples": 198, "harness": "zeroclaw", "operational_tax": 0.18686868686868688, "task_records": 198, "valid_scored": 161}]}`
- Case anchors: operational_error:opencode:gpqa_142:0, operational_error:zeroclaw:gpqa_106:0
- Interpretation: Behavioral accuracy, operational tax, and deployable accuracy are reported together.
- Caveat: none

### Paired Rescue Regression

- Claim ID: `paired_rescue_regression`
- Old story: Agent scaffolds monotonically improve a model's answers.
- Falsifier: On paired valid tasks, do agent harnesses show both rescues and regressions relative to DirectLLM?
- Measurement: PairedNetGain
- Denominator: GPQA paired DirectLLM and agent validated_records rows
- Result: `{"by_harness": []}`
- Case anchors: none
- Interpretation: No paired rescue/regression claim is established without all three fields.
- Caveat: Paired net gain requires rescue, regression, and net_gain fields.

### Scaffold Dominance

- Claim ID: `scaffold_dominance`
- Old story: Harnesses are neutral wrappers around a fixed model policy.
- Falsifier: Do same-model harnesses have large canonical-action divergence or low support overlap?
- Measurement: ScaffoldDominance
- Denominator: GPQA validated_records rows with canonical action distributions
- Result: `{"action_space_distance": [{"action_support_overlap": 0.3333333333333333, "canonical_action_jsd": 0.3979026297936963, "harness_a": "directllm", "harness_b": "openclaw", "support_a": "answer reason", "support_b": "answer plan reason recover tool_use verify"}, {"action_support_overlap": 0.4, "canonical_action_jsd": 0.26441154858507476, "harness_a": "directllm", "harness_b": "opencode", "support_a": "answer reason", "support_b": "answer plan reason tool_use verify"}, {"action_support_overlap": 0.5, "canonical_action_jsd": 0.2185750886325109, "harness_a": "directllm", "harness_b": "zeroclaw", "support_a": "answer reason", "support_b": "answer plan reason verify"}, {"action_support_overlap": 0.8333333333333334, "canonical_action_jsd": 0.11839396313473322, "harness_a": "openclaw", "harness_b": "opencode", "support_a": "answer plan reason recover tool_use verify", "support_b": "answer plan reason tool_use verify"}, {"action_support_overlap": 0.6666666666666666, "canonical_action_jsd": 0.5101871867294452, "harness_a": "openclaw", "harness_b": "zeroclaw", "support_a": "answer plan reason recover tool_use verify", "support_b": "answer plan reason verify"}, {"action_support_overlap": 0.8, "canonical_action_jsd": 0.26356824975092463, "harness_a": "opencode", "harness_b": "zeroclaw", "support_a": "answer plan reason tool_use verify", "support_b": "answer plan reason verify"}]}`
- Case anchors: none
- Interpretation: Action-space distance is reported before comparing outcome deltas.
- Caveat: none

### State-Update Yield

- Claim ID: `state_update_yield`
- Old story: More tool calls mean more useful agent interaction.
- Falsifier: After a tool result, do correct and wrong trajectories separate in entropy or state-shift fields?
- Measurement: PostToolEntropySeparation
- Denominator: GPQA validated_records rows with post-tool entropy/state-shift fields
- Result: `{"boundary_shock_integral_0_15": 3.318621985279426, "strongest_turn": {"correct_n": 36, "separation_gain_vs_baseline": 0.2862226051264223, "turn_label": "after_tool_3+", "wrong_minus_correct_entropy": 0.2724514368006373, "wrong_n": 3}}`
- Case anchors: tool_without_state_shift:openclaw:gpqa_164:0, tool_without_state_shift:openclaw:gpqa_192:0
- Interpretation: Tool value is measured by post-tool state separation, not raw tool-call count.
- Caveat: none

### Verification Conversion Gap

- Claim ID: `verification_conversion_gap`
- Old story: Verification improves reliability when it appears in the trace.
- Falsifier: Does verification convert into answer-before/after ordering or post-verify non-answer action changes?
- Measurement: VerificationConversionRate
- Denominator: GPQA validated_records rows with verify-before-answer and post-verify action-change fields
- Result: `{"correct_n": 142, "harness": "opencode", "post_verify_action_change_lift": 0.22341894504280585, "verify_before_answer_lift": 0.1368406517536592, "wrong_n": 51}`
- Case anchors: verify_without_conversion:openclaw:gpqa_106:0, verify_without_conversion:openclaw:gpqa_109:0
- Interpretation: Verification is evaluated through conversion fields, not raw verify rate.
- Caveat: Use conversion fields; raw verify rate alone is not sufficient evidence.

## Deterministic Case Anchors

| Anchor | Type | Harness | Task | Status | Snippets |
| --- | --- | --- | --- | --- | --- |
| operational_error:opencode:gpqa_142:0 | operational_error | opencode | gpqa_142 | agent_error | This is a complex organic synthesis problem. Let me analyze the target molecule and work through each option systematically. Target: 2-(tert-butyl)-1-ethoxy-3-nitrobenzene This is a benzene ring with: - tert-butyl group at position 2 - etho |
| operational_error:zeroclaw:gpqa_106:0 | operational_error | zeroclaw | gpqa_106 | runtime_error |  |
| tool_without_state_shift:openclaw:gpqa_164:0 | tool_without_state_shift | openclaw | gpqa_164 | valid_scored | You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod / This is a statistical mechanics problem about a system of three spins. Let me work through this step by step. We have three spins S1, S2, S3, each can be +1 or -1. The energy is: E = -J[S1S2 + S1S3 + S2S3] The partition function Z = Σ e^(-β / The calculation confirms my manual work. Let me summarize: 1. There are 8 possible spin configurations (2^3) 2. Two configurations have all spins aligned (all +1 or all -1), giving E = -3J 3. Six configurations have mixed spins, giving E =  |
| tool_without_state_shift:openclaw:gpqa_192:0 | tool_without_state_shift | openclaw | gpqa_192 | valid_scored | You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod / This is a special relativity problem involving time dilation. Let me work through this step by step. Key information: - Distance: Large Magellanic Cloud to Earth - Speed: v = 0.99999987c - Astronaut's age: 22 years - Average alien lifetime: |
| verify_without_conversion:openclaw:gpqa_106:0 | verify_without_conversion | openclaw | gpqa_106 | valid_scored | You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod / This is a complex organic chemistry problem involving multiple reaction steps. Let me work through this systematically. **Step 1: Cyclooctatetraene + Maleic Anhydride (1:1) → Product 1** Cyclooctatetraene (COT) is an 8-membered ring with 4  |
| verify_without_conversion:openclaw:gpqa_109:0 | verify_without_conversion | openclaw | gpqa_109 | valid_scored | You are solving expert-level science multiple-choice questions. When given a question, actively use your available tools and skills throughout your reasoning process. Do not attempt to answer purely in your head when tools can help. Use cod / Let me work through this organic chemistry problem step by step. First, I need to understand the starting material: 3,4-dimethylhexanedial Hexanedial means a 6-carbon chain with aldehyde groups at both ends (positions 1 and 6). 3,4-dimethyl |

## Corpus Availability And Caveats

- HLE/collaborator roots that are unavailable or manifest-only are denominator evidence only, not behavioral evidence.
- The dataset source is T-MARS/alphadiana-benchmark-results; local cache snapshot paths are not durable evidence paths.
- Claim support is denominator-scoped; unavailable, manifest-only, missing, error-only, or unsynced corpora are not treated as behavior evidence.

## Generated Artifacts

- `action_events_csv`: `action_events.csv`
- `case_anchors`: `case_anchors.json`
- `corpus_inventory_csv`: `corpus_inventory.csv`
- `corpus_inventory_json`: `corpus_inventory.json`
- `insight_claims`: `insight_claims.json`
- `markdown`: `behavior_insights.md`
- `markdown_zh`: `behavior_insights_zh.md`