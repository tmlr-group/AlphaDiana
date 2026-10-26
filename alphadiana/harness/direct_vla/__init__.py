"""Direct policy execution through an isolated simulator interpreter.

``agent`` runs one worker process per task stream and returns each episode's
evidence to Runner. ``worker`` executes the stream's episodes, records their
traces, and closes what it opened.
``native`` adapts simulator observations/actions and the OpenPI policy client.

The worker also runs as a plain script in simulator environments without Diana
installed, so ``worker`` and ``native`` must not import ``alphadiana``.
"""
