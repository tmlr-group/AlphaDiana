"""Functional repository/resource boundaries after the final ownership move."""

import runpy
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_tracked_directories_have_readmes():
    if not (ROOT / ".git").exists():
        pytest.skip("Directory README coverage requires the Git index")
    index = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    tracked = {Path(name) for name in index.decode().split("\0") if name}
    directories = {parent for path in tracked for parent in path.parents}
    missing = []
    for directory in sorted(directories):
        readme = directory / "README.md"
        if readme not in tracked or not (ROOT / readme).is_file():
            missing.append(readme.as_posix())
        elif not (ROOT / readme).read_text(encoding="utf-8").strip():
            missing.append(f"{readme.as_posix()} (empty)")
    assert not missing, (
        f"{len(missing)} directories need a tracked README.md describing their purpose "
        "and the files or outputs they own.\n" + "\n".join(missing)
    )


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


def test_gears_compatibility_profiles_preserve_canonical_bytes():
    legacy = ROOT / "configs/gears"
    canonical = ROOT / "configs/experiments/bio"
    assert legacy.is_dir() and not legacy.is_symlink()
    assert canonical.is_dir() and not canonical.is_symlink()
    historical_profiles = {
        "norman_seed42_cell_mean.yaml",
        "norman_seed42_gears.yaml",
        "norman_seed42_train_mean.yaml",
    }
    assert {path.name for path in legacy.glob("*.yaml")} == historical_profiles
    for name in sorted(historical_profiles):
        old_profile = legacy / name
        new_profile = canonical / name
        assert old_profile.is_file() and not old_profile.is_symlink()
        assert new_profile.is_file() and not new_profile.is_symlink()
        assert old_profile.read_bytes() == new_profile.read_bytes(), name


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
    import install
    import scripts
    from install.setup import security_guard as canonical

    assert Path(scripts.__file__).resolve() == ROOT / "scripts/__init__.py"
    assert Path(install.__file__).resolve() == ROOT / "install/__init__.py"
    assert Path(canonical.__file__).resolve() == ROOT / "install/setup/security_guard.py"
    assert not (ROOT / "scripts/setup").exists()
