# Saved runs and evidence

ResultStore writes attempt records. Artifacts reopens and rescores saved runs.
Status and statistics define how saved attempts become scores and report
inputs. Child directories own domain-specific saved evidence.

- [`store.py`](store.py)
- [`artifacts.py`](artifacts.py)
- [`statistics.py`](statistics.py)
- [`review`](review/)

For Pi on Harbor, the [Pi harness evidence reader](../harness/pi/harbor_evidence.py)
decodes the native trial. Results owns canonical persistence and reuse.
