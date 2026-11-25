# Saved runs and evidence

ResultStore writes attempt records. Artifacts reopens and rescores saved runs.
Status and statistics define how saved attempts become scores and report
inputs.

- [`store.py`](store.py)
- [`artifacts.py`](artifacts.py)
- [`statistics.py`](statistics.py)
- [`review`](review/)

[Harbor evidence](harbor.py) reads saved Pi and Terminus trials.
[OpenCode](../harness/opencode/README.md)
and [OpenClaw](../harness/openclaw/README.md) own their native archive readers.
The [Bio extension](../../extensions/bio/src/alphadiana_bio/_diana/results/bio/README.md)
reads saved Bio observations and materializes score evidence. The [robotics episode scorer](../../extensions/robotics/src/alphadiana_robotics/_diana/scorer/README.md)
uses the shared result records for persistence.
