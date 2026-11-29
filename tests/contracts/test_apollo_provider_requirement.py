"""The optional execution provider admits Apollo 0.3 and historical 3.x/4.x builds."""

from pathlib import Path

import pytest
from packaging.requirements import Requirement

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib


@pytest.mark.parametrize(
    ("version", "allowed"),
    [
        ("0.2.9", False),
        ("0.3.0rc1", False),
        ("0.3.0", True),
        ("0.3.1", True),
        ("3.0.0", True),
        ("4.0.0.dev0", True),
        ("4.0.0.dev1", True),
        ("4.9.0", True),
        ("5.0.0.dev0", False),
        ("5.0.0rc1", False),
        ("5.0.0", False),
    ],
)
def test_apollo_extra_provider_range(version, allowed):
    root = Path(__file__).resolve().parents[2]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    requirements = project["optional-dependencies"]["apollo"]
    assert len(requirements) == 1
    provider = Requirement(requirements[0])
    assert provider.name == "alphaapollo"
    assert provider.specifier.contains(version, prereleases=True) is allowed
