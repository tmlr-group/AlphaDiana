# OpenCode adapter

Prepare the OpenCode runtime and request settings, run a task and retain
outputs and usage. Deployment definitions provide the controller images.

Saved-run readers verify captured evidence offline. [Event evidence](event_evidence.py)
reads the JSONL stream and projects its native events. [Agent session evidence](agent_session_evidence.py)
binds exported SQLite session, message and part rows to the saved task and run.

- [`deploy`](deploy/)
- [`agent.py`](agent.py)
- [`configuration.py`](configuration.py)
