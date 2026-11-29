"""Functional repository/resource boundaries after the final ownership move."""

import json
import re
import runpy
import subprocess
from pathlib import Path

import pytest

from scripts.validation.sync_experiment_configs import sync_experiment_configs

ROOT = Path(__file__).resolve().parents[2]


def test_tracked_directories_have_guides():
    if not (ROOT / ".git").exists():
        pytest.skip("Directory guide coverage requires the Git index")
    index = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    tracked = {Path(name) for name in index.decode().split("\0") if name}
    github_guide = Path(".github/WORKFLOW.md")
    assert github_guide.with_name("README.md") not in tracked, (
        f"Keep GitHub contribution and automation documentation in {github_guide}."
    )
    directories = {parent for path in tracked for parent in path.parents}
    missing = []
    for directory in sorted(directories):
        guide = (
            github_guide
            if directory == github_guide.parent
            else directory / "README.md"
        )
        if guide not in tracked or not (ROOT / guide).is_file():
            missing.append(guide.as_posix())
        elif not (ROOT / guide).read_text(encoding="utf-8").strip():
            missing.append(f"{guide.as_posix()} (empty)")
    assert not missing, (
        f"{len(missing)} directories need a tracked guide describing their purpose "
        "and the files or outputs they own.\n" + "\n".join(missing)
    )


def test_historical_experiment_configs_are_synchronized():
    sync_experiment_configs(ROOT, write=False)


def test_experiment_config_sync_preserves_old_paths_without_adding_new_ones(tmp_path):
    configs = tmp_path / "configs"
    canonical = configs / "experiments/macro_runs"
    canonical.mkdir(parents=True)
    (configs / "legacy_experiment_paths.txt").write_text("macro_runs/_campaign.yaml\n")
    campaign = canonical / "_campaign.yaml"
    campaign.write_bytes(b"schema_version: 1\r\n")
    (canonical / "new.yaml").write_text("benchmark: new\n")
    legacy = configs / "macro_runs/_campaign.yaml"

    with pytest.raises(ValueError, match="Missing or out of date"):
        sync_experiment_configs(tmp_path, write=False)
    assert not legacy.exists()

    sync_experiment_configs(tmp_path, write=True)
    assert legacy.read_bytes() == campaign.read_bytes()
    assert not legacy.with_name("new.yaml").exists()

    campaign.write_bytes(b"schema_version: 2\n")
    with pytest.raises(ValueError, match="Missing or out of date"):
        sync_experiment_configs(tmp_path, write=False)
    assert legacy.read_bytes() == b"schema_version: 1\r\n"
    sync_experiment_configs(tmp_path, write=True)
    sync_experiment_configs(tmp_path, write=False)
    assert legacy.read_bytes() == campaign.read_bytes()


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
    assert (
        Path(canonical.__file__).resolve() == ROOT / "install/setup/security_guard.py"
    )
    assert not (ROOT / "scripts/setup").exists()


def test_tracked_text_contains_no_cjk_characters():
    if not (ROOT / ".git").exists():
        pytest.skip("Repository language coverage requires the Git index")
    paths = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        .decode()
        .split("\0")
    )
    cjk = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f]")
    allowed_cjk_paths = {"README_zh.md"}
    readme_zh_switcher = '<a href="README_zh.md">\u4e2d\u6587</a>'
    violations = []
    for name in filter(None, paths):
        path = ROOT / name
        if cjk.search(name):
            violations.append(f"{name}: filename")
        if name in allowed_cjk_paths:
            continue
        if not path.is_file() or path.is_symlink():
            continue
        payload = path.read_bytes()
        if b"\0" in payload:
            continue
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if path.suffix == ".json":
            text = json.dumps(json.loads(text), ensure_ascii=False)
        if name == "README.md":
            text = text.replace(readme_zh_switcher, "")
        violations.extend(
            f"{name}:{line_number}"
            for line_number, line in enumerate(text.splitlines(), 1)
            if cjk.search(line)
        )
    assert not violations, "Repository text must be English: " + ", ".join(violations)
