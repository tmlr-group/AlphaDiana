"""Direct policy execution through an isolated simulator interpreter.

``agent`` runs one worker process per task stream and returns each episode's
evidence to Runner. ``worker`` executes the stream's episodes, records their
traces, and closes what it opened.
``native`` adapts simulator observations/actions and the OpenPI policy client.
``provenance`` checks the simulator runtime against ``runtime_reference.json``.

The worker also runs as a plain script in simulator environments without Diana
installed, so ``worker``, ``native``, and ``provenance`` must not import
``alphadiana``.
"""
