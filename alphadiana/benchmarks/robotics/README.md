# Native robotics task catalogs

`benchmark.py` registers `liberopro` and `robocasa`. Catalog loading uses only
the Python standard library and Diana's benchmark contract. It does not download
assets, construct a simulator, or import policy dependencies.

## Selection and episode boundary

- LIBERO-Pro: `suites` selects published cells; `task_indices` selects upstream
  indices from 0 through 9. Omitting these fields selects all 160 tasks across
  16 cells. The unpublished `*_env` perturbations are excluded.
- RoboCasa: use `task_names`, or `task_groups` containing `target50`,
  `atomic_seen`, `composite_seen`, or `composite_unseen`. Omitting both selects
  target50. The target50 task group is separate from the environment's `split`:
  the default `pretrain` scene split follows the official OpenPI evaluator;
  `target` is an explicit alternative.
- Both accept `seed` (default 7) and `episode_index` (only 0). Each selected
  task starts a fresh task stream. This first-episode slice does not reproduce
  a full multi-episode benchmark score or support skipping into a task stream.
- Selection always preserves catalog order; configuration list order does not
  reorder tasks. Empty, duplicate, unknown, or overlapping selections fail.

Every task preserves the caller's configuration in `metadata.benchmark_config`
and its resolved execution settings in `metadata.robotics`. Task IDs include
seed, episode, and (for RoboCasa) scene split. A catalog task name is not a
policy prompt: LIBERO-Pro instructions must come from the selected BDDL, and
RoboCasa instructions must come from the environment reset.

## Sources and licensing

The two JSONL catalogs are copied from AlphaApollo `main`, retrieved on
2026-10-22:

- [LIBERO-Pro catalog](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/data_preprocess/robotics/snapshots/liberopro_task_catalog.jsonl)
- [RoboCasa365 target50 catalog](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/data_preprocess/robotics/snapshots/robocasa365_target50.jsonl)
- [LIBERO suite horizons](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/common/execution/robotics/backends/libero/runtime.py)
- [AlphaApollo upstream provenance](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/data_preprocess/robotics/UPSTREAM.md)

The JSONL task identities, order, and RoboCasa horizons are unchanged. Diana's
selection, metadata, and first-episode configuration code is new. LIBERO-Pro
contains 10 tasks per cell; RoboCasa contains 18 atomic seen, 16 composite seen,
and 16 composite unseen tasks. LIBERO policy horizons are 300 (goal), 220
(spatial), 520 (long horizon), and 280 (object).

AlphaApollo is distributed under Apache-2.0, also provided in this repository's
root `LICENSE`. Relevant source attribution: Copyright 2025–2026 Hong Kong
Baptist University (cluster), Hong Kong and TMLR Group. These catalogs contain
derived task metadata, not demonstrations, initial states, model weights, or
simulator assets. The separately provisioned [LIBERO-Pro](https://github.com/Zxy-MLlab/LIBERO-PRO)
and [RoboCasa](https://github.com/robocasa/robocasa) code and assets retain their
own upstream terms; the catalog license does not grant rights to those assets.
