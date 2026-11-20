"""Keep previously documented Bio imports and module commands available."""

from pathlib import Path

__path__ = [str(Path(__file__).with_name("services") / "_compat" / "bio")]
