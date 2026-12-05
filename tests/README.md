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

## Reproducible text and optional profiles

From this checkout, install the matching Core foundation and CLI before Diana.
The public package index may not contain their required versions; use the
source entry in the [installation guide](../docs/getting-started/installation.md).
In a fresh venv, ordinary dependency resolution can use local source siblings:

```bash
python -m pip install /absolute/AlphaCore \
  /absolute/AlphaCore/alphacore/interfaces/cli '.[cli,analysis,benchmarks,agents]' pytest
python -m pip check
python scripts/validation/test_profile.py text --collect-only -q
python scripts/validation/test_profile.py text -q -ra
```

The explicit selector is [profiles/text.txt](profiles/text.txt). It covers text
API, scorer imports, DirectLLM controls, result validity, reporting, workflow
ownership and CLI execution. It does not claim the full scientific/extension
suite. `-k` only filters after imports and cannot replace this selector.

| Optional profile | Same-revision installation prerequisite | Command |
| --- | --- | --- |
| Bio scorer contracts | `python -m pip install ./extensions/bio` | `python scripts/validation/test_profile.py bio -q -ra` |
| Robotics contracts | `python -m pip install ./extensions/robotics` | `python scripts/validation/test_profile.py robotics -q -ra` |
| MiLO neighborhood/group/plot checks | `python -m pip install './extensions/bio[bio-statistics,bio-milo-groups,bio-milo-plots]'` | `python scripts/validation/test_profile.py milo -q -ra` |

The profile runner exits 2 with named missing prerequisites before collection.
Individual MiLO files intentionally skip when their scientific dependencies,
including `numba`, are absent. MiLO expression tests additionally require the
`bio-expression-tests` extra and Scanpy; install only compatible declared
extras for the chosen broader scope. Bio and Robotics are separate extension
distributions from this checkout, not packages included by the text extras.
Full-suite qualification needs the additional per-test services, assets and
platform opt-ins in the validation guide.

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

Parent guide: [AlphaDiana repository](../README.md).
