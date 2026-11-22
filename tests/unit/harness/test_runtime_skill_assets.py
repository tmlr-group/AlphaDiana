"""Keep directory guides out of staged bundled skill inputs."""

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from alphadiana.harness import base
from alphadiana.harness.zeroclaw.agent import ZeroClawAgent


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
