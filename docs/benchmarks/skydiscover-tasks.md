# SkyDiscover task evaluation

The `evox_problems` task adapter loads explicitly selected tasks from the pinned
SkyDiscover checkout. The target receives the public task and seed, while
Diana binds the original evaluator paths and byte digests. Hebe owns the
optimization policy and experiment budgets.

EvoX names a [search method](https://arxiv.org/abs/2602.23413); the registry key
retains that historical name. Identify results by the actual selected task collection,
source revision and evaluation protocol rather than an EvoX benchmark label.

## Static tasks

Bind `repository_path`, `revision` and the explicit `problems` list. Select
the exact leaf directory for variants such as `math/heilbronn_convex/13`.
Use `initial_program` for non-Python seeds and explicit evaluator settings
when a problem ships multiple formats. Static Python evaluator compatibility
depends on the original verifier and runtime; for source that executes inside
the verifier use the isolated native path or a container where available.

HotPotQA accepts the original `initial_prompt.txt`, evaluator and config.
Its scorer needs absolute `hotpot_qa.index_root` and `hotpot_qa.hf_home`,
a separate scorer `api_key`, and an optional `api_base`. Stage the original
BM25 retriever directory `bm25s_retriever`, `wiki.abstracts.2017.jsonl`
and Hugging Face dataset cache before the run. The evaluator runs its original
DSPy program in a separate interpreter with its own credential environment and
no dataset downloads. It uses the original training-set metric in both modes.

Sky Festival accepts a text prompt from the target, generates one PNG with the
image-generation tool and scores it against the original pinned rubric. Set
`sky_festival: {}` in scorer config to use GPT-5 for generation and judging,
or provide `generator_model` and `judge_model`. Bind a separate scorer
`api_key`. Reported metadata includes the rubric breakdown, model identities
and generated image digest. Its generation protocol uses a fresh render per
measurement.

## GPUs

Use a local rootless Podman host with NVIDIA CDI. Bind
`scorer_config.gpu_mode: {image: "sha256:<local-image-ID>", device: "GPU-<uuid>"}`
and a single concurrent evaluator. Diana checks the GPU identity, official
runtime files and an offline image at scoring time. Prepare the image with
the original evaluator and its dependencies before dispatch.

- GPU Mode selects the official static task directory. The image installs the
  pinned SkyDiscover Python package and has `/benchmark/shared_eval.py` and
  `/benchmark/<task>/{evaluator.py,reference.py}`. Use H100 for vecadd,
  grayscale and trimul, or H200 for mla_decode.
- KernelBench selects `benchmarks/kernelbench` and sets a per-task
  `kernelbench: {level: 1, problem_id: 1}` block. The original resolver
  requires access to the official Hugging Face reference cache. The prepared
  image has the pinned evaluator, `run_and_check.py`, its wrapper, a CUDA runtime
  and an offline cache that reproduces the resolved seed. See the [upstream
  evaluator](https://github.com/skydiscover-ai/skydiscover/tree/700711ec4c37d0be677456f66d38461310c0bcf8/benchmarks/kernelbench/evaluator).
  Candidate and judge share the evaluation container. Treat scores as
  benchmark results under that trust model.

## Separate task factories

- [ARC-AGI-2 catalog preparation](../../alphadiana/benchmarks/skydiscover/README.md)
  binds the upstream challenge split and protects labels for an independent audit.
- [Frontier-CS example](../../configs/examples/single_rollout/pi_frontier_cs.yaml)
  binds the original C++ task assets to a separately provided official judge.
  Select numeric IDs from the chosen Frontier-CS revision. Use v1.0.0 when
  selecting the historical 172-task inventory.
- [Harbor single-file tasks](sky-harbor.md) use the original test script and
  reward protocol under their declared image and task identity.
- ALE-Bench uses Diana's existing official judge integration.

Reasonable task provisioning and reproducible scores depend on the exact
runtime, data and provider settings supplied to the run.
