"""Functional repository/resource boundaries after the final ownership move."""

from pathlib import Path
import runpy

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("family", ["macro_runs", "micro_runs", "robotics"])
def test_historical_config_parameters_match_current_profiles(family):
    legacy = ROOT / "configs" / family
    canonical = ROOT / "configs/experiments" / family
    assert legacy.is_dir() and not legacy.is_symlink()
    assert {p.relative_to(legacy) for p in legacy.rglob("*.yaml")} == {
        p.relative_to(canonical) for p in canonical.rglob("*.yaml")
    }
    for path in canonical.rglob("*.yaml"):
        # Current command comments may name the new CLI; scientific inputs stay identical.
        assert yaml.safe_load(path.read_text()) == yaml.safe_load((legacy / path.relative_to(canonical)).read_text())


def test_native_bridge_is_available_from_installed_owner():
    from importlib.resources import files

    owner = files("alphadiana.harness._native")
    assert "native" in owner.joinpath("deploy/bridge.py").read_text()
    assert owner.joinpath("deploy/package-lock.json").is_file()
    assert owner.joinpath("deploy/requirements.txt").is_file()


def test_public_example_runs_real_scoring_and_resume(tmp_path):
    example = runpy.run_path(str(ROOT / "examples/evaluate_local.py"))
    assert example["run"](tmp_path / "example") == {
        "records": 1,
        "correct": 1,
        "subject_calls": 1,
        "resume_unchanged": True,
    }


def test_repository_operator_imports_have_explicit_owners():
    import scripts
    import install
    from install.setup import security_guard as canonical

    assert Path(scripts.__file__).resolve() == ROOT / "scripts/__init__.py"
    assert Path(install.__file__).resolve() == ROOT / "install/__init__.py"
    assert Path(canonical.__file__).resolve() == ROOT / "install/setup/security_guard.py"
    assert not (ROOT / "scripts/setup").exists()
