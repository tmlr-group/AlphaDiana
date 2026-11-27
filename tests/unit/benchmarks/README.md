# Benchmark adapter tests

Check task construction, dataset contracts, candidate protocols and score
handling for the supported benchmarks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_aime_protocols.py`](test_aime_protocols.py) | 6 test functions covering versioned integer pipeline and legacy numeric are distinct; integer checker accepts whole value normalization. |
| [`test_ale_native.py`](test_ale_native.py) | 11 test functions covering legacy ale paths use the same implementations; stdio submission keeps byte streams and zero exit. |
| [`test_ale_public_reward.py`](test_ale_public_reward.py) | 4 test functions covering complete acceptance outranks partial acceptance; partial reward accounts for accepted coverage. |
| [`test_ale_submission_receipt.py`](test_ale_submission_receipt.py) | 5 test functions covering explicit workspace judges and hashes exact saved source; missing workspace does not fall back or invent a judge receipt. |
| [`test_benchmark_plugins.py`](test_benchmark_plugins.py) | 19 test functions covering benchmark module alias preserves identity; solver projection excludes evaluator bindings. |
| [`test_circle_packing_container.py`](test_circle_packing_container.py) | 8 test functions covering setup uses core runtime with the existing ownership protocol; reject nonprimitive malformed or nonfinite outputs. |
| [`test_evox_arc_catalog.py`](test_evox_arc_catalog.py) | 2 test functions covering prepares official ids and protected final bindings; subset keeps selected id and rejects invalid inputs. |
| [`test_evox_catalog.py`](test_evox_catalog.py) | 20 test functions covering prepares original relative assets without mutation or execution; refuses invalid inputs before creating catalog. |
| [`test_evox_kernelbench.py`](test_evox_kernelbench.py) | 6 test functions covering resolves selected problem with pinned resolver; refuses invalid configuration before resolution. |
| [`test_evox_native.py`](test_evox_native.py) | 30 test functions covering scorer uses runtime owned private registry and teardown; scorer forwards supervisor registry without changing identity. |
| [`test_evox_podman.py`](test_evox_podman.py) | 6 test functions covering podman keeps candidate off host and cleans container; podman timeout still removes candidate. |
| [`test_evox_sky_festival.py`](test_evox_sky_festival.py) | 2 test functions covering image scoring uses original rubric and does not require a gpu; hotpot uses private evaluator process. |
| [`test_exact_match_choice_formats.py`](test_exact_match_choice_formats.py) | 6 test functions covering captured mmmu choice formats; declared choice accepts unambiguous label and exact option. |
| [`test_flashinfer_bench.py`](test_flashinfer_bench.py) | 37 test functions covering inventory complete and diverse selection; interface order is part of digest. |
| [`test_flashinfer_memory.py`](test_flashinfer_memory.py) | 6 test functions covering parent releases cache before child without releasing baseline; reference failure cleans cache and keeps failure. |
| [`test_frontier_cs.py`](test_frontier_cs.py) | 6 test functions covering loads official statement seed and constraints; pinned assets must be clean. |
| [`test_gears_pipeline_cpu.py`](test_gears_pipeline_cpu.py) | 6 test functions covering component registration; gears end to end and cell mean zero delta. |
| [`test_math_optimization.py`](test_math_optimization.py) | 19 test functions covering swap is counted without blocking motion; goal waits and unique conflicting robots. |
| [`test_native_episode.py`](test_native_episode.py) | 13 test functions covering completed native success and failure are both scored; invalid native result is rejected not scored zero. |
| [`test_prepared.py`](test_prepared.py) | 5 test functions covering prepared formal policies are scoreable and replay without solver; environment predicate is rejected before agent setup. |
| [`test_robotics_catalog_authority.py`](test_robotics_catalog_authority.py) | 4 test functions covering canonical installed resources preserve exact bytes; complete task projection matches frozen 1e3d baseline. |
| [`test_robotics_config.py`](test_robotics_config.py) | 3 test functions covering robotics pairing is owned by benchmark; public api refuses pairing before runtime or output. |
| [`test_robotics_datasets.py`](test_robotics_datasets.py) | 15 test functions covering libero catalog has all published cells in upstream order; every libero task pins its bddl and initial states. |
| [`test_sky_harbor.py`](test_sky_harbor.py) | 8 test functions covering module command prints original task digest; preserves instructions and exposes one public source file. |
| [`test_swe_build_ownership.py`](test_swe_build_ownership.py) | 2 test functions covering task projection preserves official fields and test lists; build hooks preserve engine options and report failures. |
| [`test_swe_verifier_contract.py`](test_swe_verifier_contract.py) | 5 test functions covering remote image skips builds and preserves patch context; swe verifier failures remain unmeasured. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/benchmarks` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
