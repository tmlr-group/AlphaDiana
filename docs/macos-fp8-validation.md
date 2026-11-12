# AlphaDiana streaming validation on macOS

On 2026-11-12, the installed Diana wheel from
`7728ced8560fac307a4b483cfb241665149b71ad` ran one streaming DirectLLM
evaluation on macOS 27.2.1 arm64 with Python 3.13.18. The local oMLX
0.7.4.dev1 endpoint served
[Qwen3.8-27B-FP8 at the verified revision](https://huggingface.co/Qwen/Qwen3.8-27B-FP8/tree/c3a462cc3d38cf351f3b26cbd763469eeb74ef81).
The endpoint setup and performance tests are tracked in
[AlphaCore #24](https://github.com/tmlr-group/AlphaCore/issues/24).

Run `alphadiana run recipe.yaml -o output_dir=./mac-fp8-result` against the
local endpoint with this recipe.

```yaml
run_id: mac-fp8-one
agent:
  name: direct_llm
  version: "1.0"
  config:
    model: qwen3.8-27b-fp8
    api_base: http://127.0.0.1:18950/v1
    api_key: sk-local-only
    temperature: 0.0
    top_p: 1.0
    stream: true
    capture_logprobs: false
    max_tokens: 768
    request_timeout: 180
    max_retries: 0
    system_prompt: "Give the final answer as a single integer."
    extra_body:
      reasoning_effort: xhigh
      seed: 7
benchmark:
  name: custom
  config:
    problems:
      - id: mac-addition
        problem: "What is 8 + 3? Answer with only the number."
        answer: "11"
scorer:
  name: numeric
  config:
    tolerance: 0.0
sandbox: null
task_retries: 0
max_concurrent: 1
num_samples: 1
strict_report: true
```

The run completed 1/1 task. The JSONL contained one correct
`valid_scored` row. Accuracy, mean score, Pass@1 and Avg@1 were all 1.0.
On Python 3.10.22 and 3.13.18, the existing Diana contract checks passed
33/33 and the Apollo adapter, optional harness and score import checks
passed 13/13.
