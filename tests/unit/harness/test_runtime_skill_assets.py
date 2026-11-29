"""Keep bundled skill inputs stable across installation and staging."""

import py_compile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from alphadiana.harness import base
from alphadiana.harness.zeroclaw.agent import ZeroClawAgent
from alphadiana.workflows import campaign_assets


def test_copy_bundled_skill_keeps_upstream_reference_readmes(tmp_path):
    source = Path(base.resolve_runtime_skill_folder("anthropic-bundle"))
    destination = tmp_path / "skill"
    base.copy_runtime_skill_folder(str(source), str(destination))

    reference = Path("skills/claude-api/python/claude-api/README.md")
    assert (destination / reference).read_bytes() == (source / reference).read_bytes()
    assert (destination / "skills/claude-api/SKILL.md").is_file()
    assert (source / "skills/claude-api/README.md").is_file()
    assert not (destination / "skills/claude-api/README.md").exists()


def test_copy_custom_skill_keeps_its_readme(tmp_path):
    source = tmp_path / "custom"
    source.mkdir()
    content = "<!-- Diana repository directory guide -->\n\n# Custom notes\n"
    (source / "README.md").write_text(content, encoding="utf-8")

    destination = tmp_path / "skill"
    base.copy_runtime_skill_folder(str(source), str(destination))

    assert (destination / "README.md").read_text(encoding="utf-8") == content


def test_zeroclaw_uploads_only_bundled_skill_inputs():
    source = Path(base.resolve_runtime_skill_folder("advanced-maths"))
    agent = ZeroClawAgent.__new__(ZeroClawAgent)
    agent._skill_folder = str(source)
    sandbox = mock.Mock()
    sandbox.execute.return_value = SimpleNamespace(exit_code=0)

    agent._upload_skill_folder(sandbox, {"workspace_dir": "/workspace"})

    bundle = "/workspace/skills/advanced-maths/"
    paths = {call.args[0] for call in sandbox.upload.call_args_list}
    assert bundle + "SKILL.md" in paths
    assert bundle + "references/INDEX-LOCAL.md" in paths
    assert not any(name.endswith("/README.md") for name in paths)


def test_bundled_guide_marker_recognizes_crlf(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "_BUNDLED_SKILLS", tmp_path)
    guide = tmp_path / "README.md"
    guide.write_bytes(b"<!-- Diana repository directory guide -->\r\n\r\n# Guide\r\n")

    assert not base.is_runtime_skill_file(guide)


def test_campaign_materializes_the_same_skill_files_as_direct_staging(tmp_path):
    agent_config = {"skill_folder": "advanced-maths"}
    campaign_assets.freeze_agent_assets(agent_config)
    config = SimpleNamespace(
        agent_config=agent_config, output_dir=tmp_path, run_id="run"
    )
    campaign_assets.materialize_agent_assets(config)

    direct = tmp_path / "direct"
    source = base.resolve_runtime_skill_folder("advanced-maths")
    base.copy_runtime_skill_folder(source, str(direct))

    def files(root):
        return {
            path.relative_to(root): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file()
        }

    assert files(Path(agent_config["skill_folder"])) == files(direct)


@pytest.fixture
def bundled_python_skill(tmp_path, monkeypatch):
    root = tmp_path / "bundled"
    skill = root / "python-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# Python skill\n", encoding="utf-8")
    (skill / "helper.py").write_text("value = 42\n", encoding="utf-8")
    monkeypatch.setattr(base, "_BUNDLED_SKILLS", root)
    return skill


@pytest.mark.parametrize("location", ["cache", "legacy", "optimized"])
def test_copy_bundled_skill_ignores_generated_bytecode(
    bundled_python_skill, tmp_path, location
):
    source = bundled_python_skill
    suffix = {"legacy": ".pyc", "optimized": ".pyo"}.get(location)
    compiled = str(source / f"helper{suffix}") if suffix else None
    bytecode = Path(py_compile.compile(str(source / "helper.py"), cfile=compiled))
    assert bytecode.is_file()

    destination = tmp_path / "staged"
    base.copy_runtime_skill_folder(str(source), str(destination))

    assert not base.is_runtime_skill_file(bytecode)
    assert {
        path.relative_to(destination).as_posix() for path in destination.rglob("*")
    } == {"SKILL.md", "helper.py"}


def test_bundled_snapshot_identity_ignores_generated_bytecode(
    bundled_python_skill, tmp_path
):
    before = {"skill_folder": str(bundled_python_skill)}
    campaign_assets.freeze_agent_assets(before)
    py_compile.compile(str(bundled_python_skill / "helper.py"))
    after = {"skill_folder": str(bundled_python_skill)}
    campaign_assets.freeze_agent_assets(after)

    assert after[campaign_assets.SNAPSHOT_KEY] == before[campaign_assets.SNAPSHOT_KEY]
    config = SimpleNamespace(agent_config=after, output_dir=tmp_path, run_id="run")
    campaign_assets.materialize_agent_assets(config)
    assert {path.name for path in Path(after["skill_folder"]).iterdir()} == {
        "SKILL.md",
        "helper.py",
    }


def test_zeroclaw_skips_bundled_bytecode(bundled_python_skill):
    py_compile.compile(str(bundled_python_skill / "helper.py"))
    agent = ZeroClawAgent.__new__(ZeroClawAgent)
    agent._skill_folder = str(bundled_python_skill)
    sandbox = mock.Mock()
    sandbox.execute.return_value = SimpleNamespace(exit_code=0)

    agent._upload_skill_folder(sandbox, {"workspace_dir": "/workspace"})

    paths = {call.args[0] for call in sandbox.upload.call_args_list}
    assert paths == {
        "/workspace/skills/python-skill/SKILL.md",
        "/workspace/skills/python-skill/helper.py",
    }


def test_custom_skill_preserves_bytecode(bundled_python_skill, tmp_path):
    source = tmp_path / "custom"
    source.mkdir()
    (source / "helper.py").write_text("value = 42\n", encoding="utf-8")
    bytecode = Path(py_compile.compile(str(source / "helper.py")))
    destination = tmp_path / "custom-staged"

    base.copy_runtime_skill_folder(str(source), str(destination))

    assert base.is_runtime_skill_file(bytecode)
    assert (
        destination / bytecode.relative_to(source)
    ).read_bytes() == bytecode.read_bytes()
    config = {"skill_folder": str(source)}
    campaign_assets.freeze_agent_assets(config)
    assert (
        bytecode.relative_to(source).as_posix()
        in config[campaign_assets.SNAPSHOT_KEY]["files"]
    )
