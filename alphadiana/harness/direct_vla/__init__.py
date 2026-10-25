"""Direct policy execution through an isolated simulator interpreter.

``agent`` runs one worker process per task and returns its evidence to Runner.
``worker`` executes the episode, records its trace, and closes what it opened.
``native`` adapts simulator observations/actions and the OpenPI policy client.

The worker also runs as a plain script in simulator environments without Diana
installed, so ``worker`` and ``native`` must not import ``alphadiana``.
"""
