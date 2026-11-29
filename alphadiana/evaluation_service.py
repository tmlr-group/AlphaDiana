"""Keep the versioned dashboard provider import used by the Core GUI."""

from pathlib import Path

# Resolve only the published provider and model imports, with no eager service imports.
__path__ = [str(Path(__file__).with_name("services") / "_compat" / "evaluation_service")]
