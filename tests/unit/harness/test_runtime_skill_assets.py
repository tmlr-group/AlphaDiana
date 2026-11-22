"""Keep directory guides out of staged bundled skill inputs."""

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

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
