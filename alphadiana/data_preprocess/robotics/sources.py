"""Resolve preparation sources using Core and the Diana checkout default."""
from pathlib import Path
from alphacore.environments.robotics.sources import VERSIONS, git_output
from alphacore.environments.robotics.sources import source as _source


def source(name: str) -> Path:
    return _source(name, default_root=Path(__file__).resolve().parents[3] / "third_party")
