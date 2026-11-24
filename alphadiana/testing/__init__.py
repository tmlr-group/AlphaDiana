"""Explicit deterministic test fixtures; no services start on import."""

from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)
