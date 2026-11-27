# Test ownership

| Directory in a Git checkout | Scope |
| --- | --- |
| `unit/` | Capability and workflow tests grouped by owner |
| `contracts/` | Public imports, serialization, migration checks and repository layout |
| `integration/` | Cross-capability, installed-provider, artifact and environment boundaries |
| `fixtures/` | Shared recorded inputs. Domain-specific fixtures live next to their tests. |
| `models/` | TLA+ models and TLC drivers for job lifecycle invariants |
| `proofs/` | Lean reference implementations, proofs and Python comparison drivers |
| `ui/` | Browser exploration of the installed dashboard on local fixtures |

External tests declare their prerequisites. Check the fixture and environment
requirements before running GPU, container or service integration cases.

From a Git checkout, run `python -m pytest -q tests` in the qualified development environment. For
release acceptance, use the selected freshly installed artifact environment and
record exact node IDs, passes, skips and reasons. See the [validation guide](../docs/development/validation.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`contracts/`](contracts/README.md) | Check canonical module ownership, compatibility imports, repository documentation and structural migration comparisons. |
| [`fixtures/`](fixtures/README.md) | Saved JSON and JSONL records supply reproducible agent, harness and scoring inputs. |
| [`integration/`](integration/README.md) | Exercise CLI, provider, runtime, evaluator and persistence boundaries together. |
| [`models/`](models/README.md) | The TLA+ job specification models admission, cancellation, drain and directory ownership. |
| [`proofs/`](proofs/README.md) | Each child owns a proof reference, its tool configuration and a driver that compares the reference with the production Python entry point. |
| [`ui/`](ui/README.md) | The fixture server launches the real Core dashboard. |
| [`unit/`](unit/README.md) | The child directories follow Diana's runtime and operator boundaries. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [AlphaDiana repository](../README.md).
