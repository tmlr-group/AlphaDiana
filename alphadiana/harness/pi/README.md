# Pi adapter

Run Pi in native or Harbor environments and translate results to Diana
records. Tool session handling and deployable extensions live with the
adapter.

- [`assets`](assets/)
- [`deploy`](deploy/)
- [`agent.py`](agent.py)

[Harbor evidence reader](harbor_evidence.py) validates saved trial and task
identity and projects Pi's native events. It reads saved artifacts without
starting Pi or Harbor.
