# FlashInfer experiment profiles

Run these presets with the [FlashInfer benchmark guide](../../../docs/benchmarks/flashinfer-bench.md).

- [`direct.yaml`](direct.yaml) supplies settings for a direct run.
- [`qwen38_low.yaml`](qwen38_low.yaml) records the Qwen3.8 low-effort GEMM run.
- [`qwen38_no_thinking_128k.yaml`](qwen38_no_thinking_128k.yaml) records the 128k
  smoke profile with thinking disabled.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`direct.yaml`](direct.yaml) | Experiment recipe: direct; inspect its benchmark, agent, and runtime inputs. |
| [`qwen38_low.yaml`](qwen38_low.yaml) | Experiment recipe: qwen38 low; inspect its benchmark, agent, and runtime inputs. |
| [`qwen38_no_thinking_128k.yaml`](qwen38_no_thinking_128k.yaml) | Experiment recipe: qwen38 no thinking 128k; inspect its benchmark, agent, and runtime inputs. |

## GPU execution prerequisites

- Profiles select direct generation, low-effort Qwen3.8, or the no-thinking 128k condition.
- Prepare the pinned FlashInfer extra, isolated GPU execution, explicit execution admission, and immutable model revision.
- Follow the FlashInfer benchmark guide and `examples/flashinfer_direct.py`. A config check does not qualify a GPU runtime.

Parent guide: [Recorded experiment configurations](../README.md).
