# Retrospective PerturbHD benchmark

This provider evaluates the explicitly labeled, previously evaluated four-cell
archive. It does not define a new held-out benchmark or a prospective result.

- `inputs.py` verifies the manifest, deployment, matched candidate axis and
  original metric identities. It constructs public cell/split tasks separately
  from the label archive used by scoring.
- `benchmark.py` registers `retrospective_perturbhd`. Each task covers all 50
  Hallmarks for one cell and split. The protocol requires its paired scorer,
  `apollo_bio_db_on`, one sample, no retries and a fresh serial run. Public tasks
  omit ground truth and private manifest metadata.
- `scorer.py` verifies the completed prediction seal and all episode evidence
  before applying the digest-bound original metrics. It retains per-Hallmark
  budget and FDR results alongside the mean budget recall.

Startup-only output is incomplete and must not be scored as a completed unit.
The archive digests and `retrospective_previously_evaluated` role remain part of
the evidence. Import and fixture checks do not reproduce the scientific run.

Parent guide: [Bio benchmark providers](../README.md).
