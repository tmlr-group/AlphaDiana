"""Resolve preparation sources using Core and the Diana checkout default."""

from pathlib import Path

import alphadiana
from alphacore.environments.robotics.sources import (
    VERSIONS as VERSIONS,
    git_output as git_output,
    source as _source,
)

__all__ = ["VERSIONS", "git_output", "source"]


def source(name: str) -> Path:
    return _source(
        name,
        default_root=Path(alphadiana.__file__).resolve().parent.parent / "third_party",
    )
