"""Native Pi harness. Consumer records use the public harness.capture port."""

from pathlib import Path
from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)
# Keep the published Harbor imports available without importing either module.
__path__.insert(1, str(Path(__file__).with_name("_legacy")))
