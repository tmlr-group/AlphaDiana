# Bio analysis guides

[Native observations](native-bio-observations.md) explains saved-run inspection.
[BioLLM batch](biollm-batch.md) and [clustering](biollm-clustering.md) cover exports.
[Energy distance](pertpy-energy-distance.md) and [statistical tests](pertpy-statistics.md)
describe analysis of prepared inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`biollm-batch.md`](biollm-batch.md) | Install AlphaDiana with the `bio-biollm-batch` extra. |
| [`biollm-clustering.md`](biollm-clustering.md) | Install AlphaDiana with the `bio-clustering` extra. |
| [`native-bio-observations.md`](native-bio-observations.md) | `alphadiana.results.bio.saved_episode.read_saved_episode` reads retained episode files into Diana's existing saved-provider evidence contract. |
| [`pertpy-energy-distance.md`](pertpy-energy-distance.md) | Install AlphaDiana with the `bio-distance` extra. |
| [`pertpy-statistics.md`](pertpy-statistics.md) | Install AlphaDiana with the `bio-statistics` extra to use these Python APIs. |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../../README.md) and the [installation availability guide](../../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [Bio preparation and scoring tests](../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio extension guides](../README.md).
