# Upstream provenance for the robotics preparers

Each benchmark under this package records its own upstream pins, license
boundary, and asset story below. The sections are independent: a preparer
documents only the upstream it reads, and neither vendors upstream source.

## LIBERO upstream and provenance boundary

AlphaDiana packages `snapshots/libero_task_catalog.jsonl`, generated from
official LIBERO revision `8f1084e3132a39270c3a13ebe37270a43ece2a01`
through the pinned VLA harness boundary. `prepare_libero.py` validates the
catalog digest and source pins, then emits one row per Task. It does not accept
caller-supplied Task metadata or source paths, import a simulator, download
Demonstrations, convert trajectories, or start MuJoCo.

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

Upstream surfaces describe different artifacts under different licenses:

- Official project: https://github.com/Lifelong-Robot-Learning/LIBERO
- The repository `LICENSE` covers the LIBERO code under MIT.
- The repository README states that the released LIBERO datasets use CC BY 4.0.
- The Hugging Face card at
  https://huggingface.co/datasets/yifengzhu-hf/LIBERO-datasets declares
  Apache-2.0 in its metadata.

Those statements do not establish that one license applies equally to code,
Task definitions, Initial States, assets, and Demonstrations. The preparer
therefore records `unverified` license and ownership values by default; callers
may set explicit values only when the selected official artifacts provide the
corresponding evidence.

`source_revision` comes from the catalog's enforced upstream pin and is recorded
in the manifest and prepared rows. Preparation rejects a changed catalog,
sidecar, harness pin, simulator pin, row count, suite count, or task ordering.
The generator separately requires an explicit clean checkout at the pinned
revision; ordinary preparation has no checkout fallback.

`environment_version` is a separate runtime compatibility label required by
the shared robotics task schema. It neither selects source files nor proves the
runtime identity. The Evaluation Profile owns the expected Simulator/runtime
revision, and formal preflight must reject disagreement among the Profile,
prepared task, and executing Backend.

The official benchmark `Task` record uses `language` for the instruction and a
separate `problem="Libero"` label. The preparer writes `language` to the public
`statement` and preserves `problem` as private source metadata. Demonstration
HDF5s are outside the task catalog and cannot affect `source_record_id` or
`task_uid`.

### Task catalog migration

Builder 10 / dataset v2 stores one immutable row per official Task and records
`initial_state_count`; the Evaluation Profile expands that Task into ordered
rollouts. Builder 10 replaces the builder-9 submodule input with the packaged
catalog. Earlier builds are not interchangeable with this provenance boundary;
rebuild both built-in LIBERO profile inputs rather than relabeling a directory.

Maintainers regenerate or check the catalog from an explicit clean official
checkout before changing either source pin:

```bash
python -m alphacore_cli.evaluation.data_robotics_generate_libero_catalog \
  --benchmark libero \
  --source-root /absolute/path/to/LIBERO
```

Add `--check` to compare an existing packaged catalog without replacing it.
Catalog generation reads Initial States under AlphaApollo's scoped NumPy-only
safe-globals compatibility context. Runtime reset applies the same compatibility
inside the harness image; host preparation never unpickles Initial States.

## CALVIN upstream and provenance boundary

CALVIN is two repositories, and AlphaApollo pins them independently:

| Gitlink | Revision | Owns |
| --- | --- | --- |
| `third_party/calvin` | `fa03f01f19c65920e18cf37398a9ce859274af76` | benchmark, LH-MTLC protocol, task oracle config, language annotations |
| `third_party/calvin_env` | `797142c588c21e76717268b7b430958dbd13bf48` | the PyBullet simulator, scenes, robot, cameras |

```bash
git submodule update --init --depth 1 third_party/calvin third_party/calvin_env
```

### Why the vendored gitlink is refused

`calvin` vendors `calvin_env` as its own submodule, and that gitlink records
`1431a46bd36bde5903fb6345e68b5ccc30def666` (2022-04-29) — seven commits behind
`calvin_env` `main`, four of which change rollout behaviour:

| `calvin_env` commit | What it changes |
| --- | --- |
| `6e7ceaa` | `get_env(..., scene=…)` actually assigns the merged `render_conf.scene`; before it, requesting a scene silently kept the previous one |
| `27a27a2` | `relative_to_absolute` copies the action before scaling, so the environment stops mutating the caller's action array in place |
| `5a0eb8a` | adds dict-form actions and joint-space control, changing `Robot.apply_action` semantics |
| `797142c` | resets lights before buttons and derives button state from light state — *"fix bug in button during rollouts"*, on the `turn_on_led` / `turn_off_led` path |

The documented upstream Quick Start (`git clone --recurse-submodules` then
`sh install.sh`) lands on the stale revision, so a checkout that merely looks
official can carry all four defects. AlphaApollo pins `797142c` deliberately:
between reproducing an old defect and running correct code, the recorded pins
make the choice auditable either way, and `27a27a2` in particular is required
for honest evidence — without it an action logged after `env.step` is the
scaled value, not what the policy emitted.

Because `calvin`'s own gitlink still points at `1431a46`, an initialized
`third_party/calvin/calvin_env` working tree would put a second, older simulator
on the import path and make "which simulator ran" undecidable from the pins.
`require_pinned_source()` refuses that state rather than preferring one silently.
Leave it deinitialized:

```bash
git -C third_party/calvin submodule deinit -f calvin_env
```

This is a comparability-versus-correctness call, and it is recorded rather than
inherited. No survey has been done of which `calvin_env` revision published
leaderboard numbers were produced on, so any AlphaApollo number must name both
pins instead of claiming parity with published results.

### What the preparer reads

`prepare_calvin.py` enumerates the official evaluation chains by executing
upstream `calvin_agent.evaluation.multistep_sequences.get_sequences(1000)` from
the pinned checkout. It reads no `.npz` frames, downloads no corpus, and starts
no simulator; a chain's `(robot_obs, scene_obs)` is reconstructed at reset from
its symbolic initial condition, exactly as `evaluate_policy.py` does.

Importing that module the ordinary way is not possible for a metadata build:
`calvin_agent.evaluation.utils` reaches `calvin_agent.models.mcil` and pulls in
torch, pytorch-lightning, hydra, OpenCV and pyhash. `multistep_sequences`
depends on exactly one upstream name, `temp_seed`, so `_prepare_calvin/
checkout.py` executes that single function straight out of the pinned `utils.py`
source and loads `multistep_sequences.py` itself unmodified. No upstream
enumeration logic is retyped into this repository; the shim refuses to run if
upstream's `temp_seed` ever grows a decorator it does not expect.

`get_sequences` fans work out over a `ProcessPoolExecutor` whose worker function
is pickled by qualified name, so preparation requires the `fork` start method
and says so rather than failing inside a worker.

Two properties of the official enumeration are load-bearing and were measured at
the pinned revision rather than assumed:

- `get_sequences(N)` for `N != 1000` is **not** a prefix of the official 1,000.
  Upstream allocates chains across the 192 valid initial conditions with
  `np.array_split(range(N), 192)`, so a smaller `N` redistributes every state's
  quota. Shard by slicing prepared rows; never regenerate a smaller list.
- The result is independent of worker count, so a build is reproducible across
  machines with different CPU counts.

### Chain privacy

The prepared row is one chain, but a chain is private evaluator state. Upstream
`rollout` hands the policy `val_annotations[subtask][0]` for the current subtask
alone and calls `model.reset()` at each boundary. In this repository `statement`
is model-visible, so it carries the first subtask's instruction and nothing
else; the remaining four ride in the private `env_payload`.

`source_record_id` is public too, so it is `<suite>:<chain index>:<content
digest>` rather than the spelled-out chain: an identity string listing all five
subtask names would leak subtasks 2-5 just as effectively as the statement
would. `require_private_chain` enforces both fields, and preparation fails
rather than publishing a leaking row.

### Split labels are not part of dataset identity

`§4.1` of the governing issue sketches a `split` field on the prepared row. The
preparer deliberately omits it. `get_sequences` does not depend on the training
split, LH-MTLC always evaluates in scene **D**, and the D / ABC / ABCD label
describes which environments a *checkpoint* was trained on. Folding it into the
row would mint different `task_uid`s for byte-identical chains. The label and
the on-disk corpus path belong to the evaluation profile and run manifest, which
is where a reported number names its training split.

### Task count

The official leaderboard labels its LH-MTLC tables "(32 tasks)" while
`new_playtable_tasks.yaml`, `new_playtable_validation.yaml` and
`multistep_sequences.tasks` all declare 34. Enumerating the official 1,000
chains at the pinned revision shows **all 34 tasks occur**, so the discrepancy is
not explained by tasks that the seeded chains never reach. Per-task
`success / total` must therefore be reported over 34 tasks, and any comparison
with a leaderboard row must say so.

### Known upstream defect, observed and not corrected

[calvin#41](https://github.com/mees/calvin/issues/41) reports switched block
coordinates in scenes A and C, and it reproduces at these pins:
`PlayTableScene.get_obs()` fills the block section of `scene_obs` in YAML
declaration order, which is pink/blue/red in scene A and blue/red/pink in scene
C rather than the documented red/blue/pink.

`parse_scene_obs` uses the same order, so the round trip inside one scene is
self-consistent, and LH-MTLC always evaluates in scene **D**, where the order is
correct — the official protocol is unaffected. What is affected is the semantic
reading of `scene_obs` in the A and C *training* data. AlphaApollo records the
defect and does not correct it: reordering would diverge from every published
number.

### Licence boundary

- Official projects: https://github.com/mees/calvin and
  https://github.com/mees/calvin_env
- Both repositories carry an MIT `LICENSE` covering their code.
- The dataset terms are stated only on the project download page
  (http://calvin.cs.uni-freiburg.de/), separately from the code licence.

Those statements do not establish one licence for code, task definitions,
annotations, and the recorded play corpus alike, so the preparer records
`unverified` licence and ownership by default. Callers may set explicit values
only with evidence for the specific artifacts they prepared.

`environment_version` defaults to `calvin-<sha>+calvin_env-<sha>` because a
CALVIN result is only interpretable against the pair; reporting one revision
would hide exactly the divergence documented above. As with LIBERO it is a
runtime compatibility label, not proof of runtime identity: the evaluation
profile owns the expected revisions and preflight must reject disagreement
between profile, prepared task, and executing backend.

## LIBERO-Pro upstream and provenance boundary

Native LIBERO-Pro follows issue #463 and profile `liberopro_native_v1`:

- Official source: `Zxy-MLlab/LIBERO-PRO` at
  `13613f0cc90e3869b157d34f7a88e7d6041cd423`, installed only inside the pinned
  harness image.
- Published assets: `zhouxueyang/LIBERO-Pro` at HF revision
  `c86fc3b8293185a6f373677018ff3e37f8391602`.
- The complete native benchmark contains 16 `object/swap/lan/task` cells;
  unpublished `*_env` cells are outside its denominator.
- `prepare_liberopro --prepare-assets` creates the AlphaApollo input manifest
  from downloaded files only after checking their pinned upstream identities.
  This manifest is not supplied by the HF dataset. The command also writes
  verified upstream tree metadata for offline preparation.
- Task preparation validates the packaged Pro catalog and published asset
  contents before loading initial states. The runtime requires each prepared
  asset path to match its catalog task as well as its recorded hash before reset.
- The Python preparer includes `environment_version` in the build identity. Reusing
  a build with a different version is rejected; use a separate output root or
  explicitly rebuild with `if_exists="refresh"`. Builds created before this field
  was fingerprinted also require rebuilding.
- Builder 3 / dataset v2 stores one row per official Task and replaces the host
  Pro checkout with the digest-bound catalog. Older builds must be rebuilt rather
  than relabeled.

Use the [AlphaApollo robotics provisioning guide](https://github.com/tmlr-group/AlphaApollo/blob/402fc3d9c667d226b730bf82551bfeb9ca1eace0/docs/guides/environments/robotics.md)
for the preparation command and pinned asset snapshot.
No packaged LIBERO-Pro distribution is an accepted source of benchmark identity.

## RoboCasa365 official OpenPI protocol

The canonical evaluator follows
[robocasa-benchmark/openpi](https://github.com/robocasa-benchmark/openpi/blob/5a6beda9ff99da30b4e1b59320f6a32971d7c397/examples/robocasa/main.py)
at `5a6beda9ff99da30b4e1b59320f6a32971d7c397`, with RoboCasa
`b4684e6ee37d377cc392e98302a6b916d588b415` and robosuite
`5ce6643f3092639d08f7b0f90ed1c6a84f50552c`. Sources are installed into the
separate simulator container; no simulator dependencies enter the host evaluator.

### Task catalog and migration

`snapshots/robocasa365_target50.jsonl` contains one row per official task:
18 atomic seen, 16 composite seen, and 16 composite unseen. Each row records
the task name, suite, and official registry horizon. Builder version 5 produces
private metadata for the `openpi` protocol and `robocasa365_12d` action format.
The public statement is a task-name placeholder; execution uses the instruction
returned by each official Gym reset.

The catalog generator reads only registry syntax from a clean pinned Git
checkout, verifies the tracked blob, and never imports RoboCasa or constructs
a scene. Its version-3 sidecar records source revisions, the registry digest,
row count, and catalog SHA-256. Catalog reads enforce content digest and pins;
the registry digest records provenance and is independently checked by
regenerating against the source:

```bash
python -m alphacore_cli.evaluation.data_robotics_generate_robocasa_snapshot --source-root /path/to/official/robocasa --output /path/to/catalog.jsonl
python -m alphacore_cli.evaluation.data_robotics_generate_robocasa_snapshot --source-root /path/to/official/robocasa --check /path/to/catalog.jsonl
```

Old version-2 fixed-scene snapshots and builder-4 prepared datasets are
incompatible. Regenerate the catalog and prepare a new build; do not relabel
old sidecars. Existing artifacts remain on disk. Scenario sampling, stored
instructions, deterministic scene replay, and scene-sweep shard merging were
removed from the generator because the official evaluator does not use them.

### Reset and model boundary

The official task environment is created once with
`gym.make("robocasa/<task>", split="pretrain", seed=7)` and reset for fifty
contiguous rollouts. The wrapper owns sampling, reset behavior and success;
there are no fixed layout/style overrides, per-row seeds, or settling actions.
The task horizon comes from the official registry. `target` remains an explicit
alternative scene split.

Model inference matches the official client: left, wrist, and right upright
Gym RGB images resized with padding to 224 pixels; a 16-element state
concatenating relative end-effector position/quaternion, base
position/quaternion, and gripper positions; fifty predicted 12-element
actions with replanning every five steps. Adapter version 4 passes values
through without changing gripper or control-mode channels. The official Gym
converter alone applies their 0.5 threshold, avoiding double conversion.

This task catalog is derived evaluation metadata, not the demonstration
trajectory datasets. Official project code is MIT; assets and datasets have
their own upstream licenses. Source and catalog checks do not attest to the
contents of the separately provisioned asset tree or certify evaluation scores.
