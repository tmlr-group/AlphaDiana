"""Direct policy execution through an isolated simulator interpreter.

``agent`` binds Runner tasks to a worker process and retains native artifacts.
``worker`` owns one episode's execution, evidence recording, and cleanup.
``native`` adapts simulator observations/actions and the OpenPI policy client.

The worker also runs as a standalone script in a separate environment. Keep
its startup imports independent of Diana and optional simulator dependencies.
"""
