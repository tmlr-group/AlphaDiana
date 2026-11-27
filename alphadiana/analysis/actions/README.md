# Action and trajectory analysis

Parse saved trajectories, label actions under a shared protocol and produce
action-space or trajectory reports. Use the report modules for generated
tables and figures.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`action_prompt.md`](action_prompt.md) | You classify the function of one highlighted action in its original before/after context. |
| [`action_space_report.py`](action_space_report.py) | Report rendering and artifact writers for action-space analysis. |
| [`features.py`](features.py) | Record feature extraction and clustering of those feature views. |
| [`keyword_baseline.py`](keyword_baseline.py) | Archived deterministic action-intent baseline for historical reproduction. |
| [`llm_annotations.py`](llm_annotations.py) | Cached LLM action segmentation over full saved trajectories. |
| [`protocol.py`](protocol.py) | The fixed-target six-class contract shared by API and human-audit runner. |
| [`trajectories.py`](trajectories.py) | Action-sequence motifs, outcome metrics and representative trajectory selection. |
| [`trajectory_report.py`](trajectory_report.py) | GPQA trajectory report renderers and artifact writers. |

## Protocol and rendering ownership

- `protocol.py` and `action_prompt.md` own the fixed-target audit contract. Full-trajectory segmentation remains explicit in `llm_annotations.py`.
- `features.py` and `trajectories.py` derive measurements; report modules render and persist them.
- Select the historical keyword baseline explicitly. Do not replace a failed LLM annotation with a keyword result under the same label.

## Verification

Use [tests for this capability](../../../tests/unit/analysis/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Saved-run analysis](../README.md).
