# Apollo DB-on evaluation adapter

`agent.py` registers `apollo_bio_db_on` as a task-owned resident STATE adapter.
It invokes Apollo's public `DBOnRuntime`; Apollo retains ownership of the Pi,
STATE and episode lifecycle.

Setup requires a deployment path and exact SHA-256, a new output directory and
an explicit boolean `startup_only`. Each public task must match the frozen cell,
split, candidate axis and Hallmarks in that deployment.

The adapter verifies each episode and records its digest. A full task writes a
`prediction-seal.json` referencing all episode evidence for independent scoring.
Startup-only execution stops after one verified Hallmark, writes `startup.json`
with `startup_only_unscored`, and raises `StartupCheckComplete` with a partial
response. That response is not a complete prediction or a benchmark score.

Teardown closes the owned Apollo runtime. This guide describes the adapter
contract; it does not certify a real STATE service or a completed experiment.

Parent guide: [Bio agent providers](../README.md).
