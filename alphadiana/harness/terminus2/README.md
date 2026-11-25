# Terminus 2 adapter

Submit terminal tasks and translate the job's saved results into the common
evaluation response.

- [`agent.py`](agent.py)
- [`job.py`](job.py)
- [`harbor_evidence.py`](harbor_evidence.py) reads saved Terminus ATIF trajectories
  and attributes terminal feedback to command batches. The historical
  `alphadiana.results.harbor` import resolves to this reader.
