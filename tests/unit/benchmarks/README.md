# Benchmark adapter tests

Check task construction, dataset contracts, candidate protocols and score
handling for the supported benchmarks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_aime_protocols.py`](test_aime_protocols.py) | Checks versioned integer pipeline and legacy numeric are distinct; integer checker accepts whole value normalization. |
| [`test_task_adapter_layout.py`](test_task_adapter_layout.py) | Check canonical task-adapter owners, stable registry keys, legacy import identity and published module commands. |
| [`test_ale_native.py`](test_ale_native.py) | Checks legacy ale paths use the same implementations; stdio submission keeps byte streams and zero exit. |
| [`test_ale_public_reward.py`](test_ale_public_reward.py) | Checks complete acceptance outranks partial acceptance; partial reward accounts for accepted coverage. |
| [`test_ale_submission_receipt.py`](test_ale_submission_receipt.py) | Checks explicit workspace judges and hashes exact saved source; missing workspace does not fall back or invent a judge receipt. |
| [`test_benchmark_plugins.py`](test_benchmark_plugins.py) | HLE, ALE, and EvoX loader/scorer contracts, protected projections, pinned sources, original evaluator behavior, and invalid-result attribution. |
| [`test_skydiscover_circle_packing_container.py`](test_skydiscover_circle_packing_container.py) | Checks setup uses core runtime with the existing ownership protocol; reject nonprimitive malformed or nonfinite outputs. |
| [`test_skydiscover_arc_catalog.py`](test_skydiscover_arc_catalog.py) | Checks prepares official ids and protected final bindings; subset keeps selected id and rejects invalid inputs. |
| [`test_skydiscover_catalog.py`](test_skydiscover_catalog.py) | Portable catalog preparation, exclusive publication, provenance, authority-specific bindings, candidate dependencies, and serial/scorer admission. |
| [`test_skydiscover_kernelbench.py`](test_skydiscover_kernelbench.py) | Checks resolves selected problem with pinned resolver; refuses invalid configuration before resolution. |
| [`test_skydiscover_native.py`](test_skydiscover_native.py) | Trusted EvoX verification over data-only candidate RPC, supported wire values, immutable inputs, runtime identities, and error attribution. |
| [`test_skydiscover_podman.py`](test_skydiscover_podman.py) | Checks podman keeps candidate off host and cleans container; podman timeout still removes candidate. |
| [`test_skydiscover_sky_festival.py`](test_skydiscover_sky_festival.py) | Checks image scoring uses original rubric and does not require a gpu; hotpot uses private evaluator process. |
| [`test_exact_match_choice_formats.py`](test_exact_match_choice_formats.py) | Checks captured mmmu choice formats; declared choice accepts unambiguous label and exact option. |
| [`test_flashinfer_bench.py`](test_flashinfer_bench.py) | CPU FlashInfer contracts for pinned data, public/private projections, official outcome accounting, saved evidence, and smoke-to-full resume. |
| [`test_flashinfer_memory.py`](test_flashinfer_memory.py) | Checks parent releases cache before child without releasing baseline; reference failure cleans cache and keeps failure. |
| [`test_skydiscover_frontier_cs.py`](test_skydiscover_frontier_cs.py) | Checks loads official statement seed and constraints; pinned assets must be clean. |
| [`test_gears_pipeline_cpu.py`](test_gears_pipeline_cpu.py) | Checks component registration; gears end to end and cell mean zero delta. |
| [`test_math_optimization.py`](test_math_optimization.py) | Checks swap is counted without blocking motion; goal waits and unique conflicting robots. |
| [`test_native_episode.py`](test_native_episode.py) | Checks completed native success and failure are both scored; invalid native result is rejected not scored zero. |
| [`test_prepared.py`](test_prepared.py) | Checks prepared formal policies are scoreable and replay without solver; environment predicate is rejected before agent setup. |
| [`test_robotics_catalog_authority.py`](test_robotics_catalog_authority.py) | Checks canonical installed resources preserve exact bytes; complete task projection matches frozen 1e3d baseline. |
| [`test_robotics_config.py`](test_robotics_config.py) | Checks robotics pairing is owned by benchmark; public api refuses pairing before runtime or output. |
| [`test_robotics_datasets.py`](test_robotics_datasets.py) | Checks libero catalog has all published cells in upstream order; every libero task pins its bddl and initial states. |
| [`test_harbor_single_file.py`](test_harbor_single_file.py) | Checks module command prints original task digest; preserves instructions and exposes one public source file. |
| [`test_swe_build_ownership.py`](test_swe_build_ownership.py) | Checks task projection preserves official fields and test lists; build hooks preserve engine options and report failures. |
| [`test_swe_verifier_contract.py`](test_swe_verifier_contract.py) | Checks remote image skips builds and preserves patch context; swe verifier failures remain unmeasured. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/benchmarks` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
