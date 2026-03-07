1. 
alphadiana/agent/openclaw.py:
try:
    from openclaw import OpenClaw
except ImportError:
    raise RuntimeError(
        "OpenClaw is not installed. Install with: pip install openclaw"
    )

pip install openclaw这里不对，请参考这里的教程来部署openclaw: https://github.com/alibaba/ROCK/blob/master/examples/agents/openclaw/REAMDE.md



2. 
alphadiana/benchmark/aime.py
dataset = load_dataset("AI-MO/aimo-validation-aime", split=split)

configs/examples/openclaw_aime2024.yaml
benchmark:
  name: aime
  config:
    year: "2024"
    split: "train"


数据集的传入参数直接用hf repo path，比如HuggingFaceH4/aime_2024，不要写死到alphadiana/benchmark/aime.py中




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

最终目标是用OpenClaw这个agent system (model选Qwen3-8B), 跑通AIME2024 (https://huggingface.co/datasets/HuggingFaceH4/aime_2024), 拿到最后的准确率指标

为了达到这个目的，我们需要分阶段设立目标，比如部署跑通OpenClaw, 你可以帮我生成阶段性目标到target.md，以便用来生成单元测试文件到tests
