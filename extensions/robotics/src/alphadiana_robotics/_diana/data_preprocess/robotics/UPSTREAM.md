# Upstream provenance for the robotics preparers

Each robotics preparer in this package documents the upstream it reads: source
pins, license boundary and assets. No preparer vendors upstream source.

| Benchmark | Preparer | Upstream source pin | Current builder |
| --- | --- | --- | --- |
| [LIBERO](#libero-upstream-and-provenance-boundary) | `prepare_libero.py` | LIBERO `8f1084e3132a39270c3a13ebe37270a43ece2a01` | 10 (dataset v2) |
| [LIBERO-Pro](#libero-pro-upstream-and-provenance-boundary) | `prepare_liberopro.py` | LIBERO-PRO `13613f0cc90e3869b157d34f7a88e7d6041cd423`; HF assets `c86fc3b8293185a6f373677018ff3e37f8391602` | 4 (dataset v2) |
| [RoboCasa365](#robocasa365-official-openpi-protocol) | `prepare_robocasa.py` | RoboCasa `b4684e6ee37d377cc392e98302a6b916d588b415`; robosuite `5ce6643f3092639d08f7b0f90ed1c6a84f50552c` | 5 |

Shared rules:

- **Licenses.** Upstream projects state different licenses for code, task
  definitions, initial states, assets and demonstrations. The preparers record
  `unverified` license and ownership values by default; callers may set
  explicit values only when the selected official artifacts provide evidence
  for them.
- **`environment_version`** is a runtime compatibility label required by the
  shared robotics task schema. It neither selects source files nor proves the
  runtime identity. The Evaluation Profile owns the expected simulator/runtime
  revision, and formal preflight must reject disagreement among the Profile,
  prepared task and executing backend.
- **Migration.** Builds from older builder versions are not interchangeable
  with the current provenance boundary; rebuild them rather than relabeling a
  directory or sidecar.

## LIBERO upstream and provenance boundary

AlphaDiana packages `snapshots/libero_task_catalog.jsonl`, generated from the
official LIBERO revision above through the pinned VLA harness boundary.

```text
packaged catalog + metadata sidecar
        │
        ├── harness and simulator pins
        ├── content digest
        └── Task registry identity and Initial-State count
                │
                ▼
         Prepared Dataset
```

`prepare_libero.py`:

- validates the catalog digest and source pins, then emits one immutable row per
  official Task, recording `initial_state_count`; the Evaluation Profile expands
  that Task into ordered rollouts;
- rejects a changed catalog, sidecar, harness pin, simulator pin, row count,
  suite count or task ordering;
- records `source_revision` from the catalog's enforced upstream pin in the
  manifest and prepared rows;
- does not accept caller-supplied Task metadata or source paths, import a
  simulator, download Demonstrations, convert trajectories or start MuJoCo, and
  has no checkout fallback.

The official benchmark `Task` record uses `language` for the instruction and a
separate `problem="Libero"` label. The preparer writes `language` to the public
`statement` and keeps `problem` as private source metadata. Demonstration HDF5s
are outside the task catalog and cannot affect `source_record_id` or
`task_uid`.

Builder 10 takes its input from the packaged catalog instead of a source
submodule; rebuild both built-in LIBERO profile inputs from older builds.

### Regenerating the catalog

Maintainers regenerate or check the catalog from an explicit clean official
checkout at the pinned revision before changing either source pin:

```bash
python -m alphacore_cli.evaluation.data_robotics_generate_libero_catalog \
  --benchmark libero \
  --source-root /absolute/path/to/LIBERO
```

- Add `--check` to compare an existing packaged catalog without replacing it.
- Catalog generation reads Initial States under AlphaApollo's scoped
  NumPy-only safe-globals compatibility context. Runtime reset applies the same
  compatibility inside the harness image; host preparation never unpickles
  Initial States.

### License sources

- Official project: https://github.com/Lifelong-Robot-Learning/LIBERO
- The repository `LICENSE` covers the LIBERO code under MIT.
- The repository README states that the released LIBERO datasets use CC BY 4.0.
- The Hugging Face card at
  https://huggingface.co/datasets/yifengzhu-hf/LIBERO-datasets declares
  Apache-2.0 in its metadata.

These statements do not establish that one license applies equally to code,
Task definitions, Initial States, assets and Demonstrations, so the shared
`unverified` default applies.

## LIBERO-Pro upstream and provenance boundary

Native LIBERO-Pro uses profile `liberopro_native_v1`.

- **Source.** `Zxy-MLlab/LIBERO-PRO` at the pin above, installed only inside the
  pinned harness image. No packaged LIBERO-Pro distribution is an accepted
  source of benchmark identity.
- **Assets.** `zhouxueyang/LIBERO-Pro` at the HF revision above.
- **Scope.** The complete native benchmark contains 16 `object/swap/lan/task`
  cells; unpublished `*_env` cells are outside its denominator.
- **Asset manifest.** `prepare_liberopro --prepare-assets` creates the
  AlphaApollo input manifest from downloaded files only after checking their
  pinned upstream identities (the HF dataset does not supply this manifest).
  The command also writes verified upstream tree metadata for offline
  preparation.
- **Validation.** Task preparation validates the packaged Pro catalog and the
  published asset contents before loading initial states. The runtime requires
  each prepared asset path to match its catalog task and its recorded hash
  before reset.
- **Build identity.** `environment_version` is derived from the pinned source
  and assets and is part of the build identity; an explicit different value is
  rejected.
- **Builder 4 / dataset v2** stores one row per official Task and replaces the
  host Pro checkout with the digest-bound catalog.

Use AlphaApollo's robotics provisioning guide
(`docs/guides/environments/robotics.md`) for the preparation command and pinned
asset snapshot.

## RoboCasa365 official OpenPI protocol

The canonical evaluator follows
[robocasa-benchmark/openpi](https://github.com/robocasa-benchmark/openpi/blob/5a6beda9ff99da30b4e1b59320f6a32971d7c397/examples/robocasa/main.py)
at `5a6beda9ff99da30b4e1b59320f6a32971d7c397`, with the RoboCasa and robosuite
pins above. Sources are installed into the separate simulator container; no
simulator dependencies enter the host evaluator.

### Task catalog

`snapshots/robocasa365_target50.jsonl` contains one row per official task: 18
atomic seen, 16 composite seen and 16 composite unseen. Each row records the
task name, suite and official registry horizon.

- Builder version 5 produces private metadata for the `openpi` protocol and the
  `robocasa365_12d` action format.
- The public statement is a task-name placeholder; execution uses the
  instruction returned by each official Gym reset.
- The catalog generator reads only registry syntax from a clean pinned Git
  checkout, verifies the tracked blob, and never imports RoboCasa or constructs
  a scene. It does no scenario sampling, stores no instructions, and does no
  scene replay, because the official evaluator uses none of them.
- Its version-3 sidecar records source revisions, the registry digest, row
  count and catalog SHA-256. Catalog reads enforce the content digest and pins;
  the registry digest records provenance and is checked by regenerating against
  the source:

```bash
python -m alphacore_cli.evaluation.data_robotics_generate_robocasa_snapshot --source-root /path/to/official/robocasa --output /path/to/catalog.jsonl
python -m alphacore_cli.evaluation.data_robotics_generate_robocasa_snapshot --source-root /path/to/official/robocasa --check /path/to/catalog.jsonl
```

Version-2 fixed-scene snapshots and builder-4 prepared datasets are
incompatible: regenerate the catalog and prepare a new build rather than
relabeling old sidecars. Existing artifacts remain on disk.

### Reset and model boundary

- **Reset.** The official task environment is created once with
  `gym.make("robocasa/<task>", split="pretrain", seed=7)` and reset for fifty
  contiguous rollouts. The wrapper owns sampling, reset behavior and success;
  there are no fixed layout/style overrides, per-row seeds or settling actions.
  The task horizon comes from the official registry. `target` remains an
  explicit alternative scene split.
- **Observation.** Left, wrist and right upright Gym RGB images resized with
  padding to 224 pixels, and a 16-element state concatenating relative
  end-effector position/quaternion, base position/quaternion and gripper
  positions.
- **Action.** Fifty predicted 12-element actions with replanning every five
  steps. Adapter version 4 passes values through without changing gripper or
  control-mode channels; the official Gym converter alone applies its 0.5
  threshold, avoiding double conversion.

### License boundary

This task catalog is derived evaluation metadata, not the demonstration
trajectory datasets. Official project code is MIT; assets and datasets have
their own upstream licenses. Source and catalog checks do not attest to the
contents of the separately provisioned asset tree or certify evaluation scores.
