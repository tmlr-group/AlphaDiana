# Bio benchmark guides

- [GEARS perturbation benchmark](gears-perturb.md)
- [Profile prediction](bio-profile-prediction.md)
- [Knowledge graph inputs](bio-knowledge-graphs.md)
- [Saved readout prechecks](bio-state-readout-precheck.md)

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio-knowledge-graphs.md`](bio-knowledge-graphs.md) | `alphadiana.data_preprocess.bio.prepare_knowledge_graph` imports local publisher files into a content-bound SQLite snapshot. |
| [`bio-profile-prediction.md`](bio-profile-prediction.md) | `bio_profile_pred` is a parallel, protected evaluation track for transcriptional perturbation **expression-profile prediction** across five Perturb-seq datasets: the four existing PerturbHD cell lines… |
| [`bio-state-readout-precheck.md`](bio-state-readout-precheck.md) | `alphadiana.data_preprocess.bio.state_readout_precheck` owns the scientific precheck and its read-only decision contract (issue #147). |
| [`gears-perturb.md`](gears-perturb.md) | `gears_perturb` evaluates single- and multi-gene transcriptional perturbation prediction on the Norman et al. (2019) K562 Perturb-seq dataset (`split="simulation"`, `seed=42`, `default_pert_graph=False`… |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../../README.md) and the [installation availability guide](../../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [Bio preparation and scoring tests](../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio extension guides](../README.md).
