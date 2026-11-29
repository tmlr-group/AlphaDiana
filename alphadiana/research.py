"""Keep the workspace backup and restore import used by the Core GUI launcher."""

from pathlib import Path

__path__ = [str(Path(__file__).with_name("services") / "_compat" / "research")]
