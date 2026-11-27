# ALE-Bench experiment profiles

The Pi feedback profile and its build inputs define the ALE public-feedback
experiment variant.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`Containerfile.pi`](Containerfile.pi) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`pi_public_feedback.yaml`](pi_public_feedback.yaml) | Experiment recipe: pi public feedback; inspect its benchmark, agent, and runtime inputs. |

## Public feedback and private scoring

- `Containerfile.pi` builds the Pi execution image. `pi_public_feedback.yaml` declares five public-feedback rounds before private scoring.
- Supply `DIANA_ALE_OUTPUT_DIR`, `PI_HARNESS_IMAGE`, `OPENAI_BASE_URL`, and `OPENAI_API_KEY` for the intended environment.
- The recipe permits `max_concurrent: 40`. Use an explicit bounded override for a smoke run.
- Keep official judge identity, candidate evidence, public feedback, and protected scoring references distinct.

Parent guide: [Recorded experiment configurations](../README.md).
