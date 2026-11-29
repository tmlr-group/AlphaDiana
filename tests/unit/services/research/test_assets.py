"""Native Studio contracts; no provider dispatch is used by these fixtures."""

import base64
import hashlib
import io
import zipfile

import pytest

from alphadiana.harness.studio.generation import admit
from alphadiana.results.review import contracts
from alphadiana.services.research.studio import StudioWorkspace


def prompt(template="Hello {{name}}", **overrides):
    return {
        "type": "text",
        "name": "Greeting",
        "folder": "research",
        "tags": ["test"],
        "template": template,
        "references": {},
        "config": {},
        **overrides,
    }


def connection():
    return {
        "name": "Local",
        "base_url": "http://127.0.0.1:9999/v1",
        "model": "fixture",
        "credential_ref": "FIXTURE_API_KEY",
        "allowed_models": ["fixture"],
        "capabilities": {"stream": True, "tools": False, "structured_output": False},
    }


@pytest.fixture
def workspace(tmp_path):
    return StudioWorkspace(tmp_path)


def save(workspace, identity, content, version=0):
    return workspace.save_asset(
        asset_id=identity,
        expected_version=version,
        content=content,
        request_id=f"save-{identity}-{version}",
    )


def resolve(workspace, **kwargs):
    return workspace.resolve_assets(
        prompt={"id": "greeting", "version": 1}, variables={"name": "Xuan"}, **kwargs
    )


def test_text_chat_composition_and_message_placeholders(workspace):
    save(workspace, "base", prompt("Be precise."))
    save(
        workspace,
        "greeting",
        prompt(
            type="chat",
            template=[
                {"role": "system", "content": "{{>base}}"},
                {"role": "placeholder", "name": "history"},
                {"role": "user", "content": "Hello {{name}}"},
            ],
            references={"base": {"id": "base", "version": 1}},
        ),
    )
    resolved = workspace.resolve_assets(
        prompt={"id": "greeting", "version": 1},
        variables={
            "name": "Xuan",
            "history": [{"role": "assistant", "content": "Earlier"}],
        },
    )
    assert resolved["content"]["messages"] == [
        {"role": "system", "content": "Be precise."},
        {"role": "assistant", "content": "Earlier"},
        {"role": "user", "content": "Hello Xuan"},
    ]
    assert len(resolved["content"]["lineage"]) == 2


def test_labels_and_nested_edits_cannot_change_prepared_bytes(workspace):
    save(workspace, "base", prompt("Original"))
    workspace.label_asset(
        kind="prompt",
        asset_id="base",
        label="production",
        version=1,
        expected_version=0,
        request_id="label-1",
    )
    save(
        workspace,
        "greeting",
        prompt(
            "{{>base}} {{name}}",
            references={"base": {"id": "base", "label": "production"}},
        ),
    )
    before = resolve(workspace)
    save(workspace, "base", prompt("Changed"), version=1)
    workspace.label_asset(
        kind="prompt",
        asset_id="base",
        label="production",
        version=2,
        expected_version=1,
        request_id="label-2",
    )
    assert before["content"]["messages"][0]["content"] == "Original Xuan"
    assert resolve(workspace)["content"]["messages"][0]["content"] == "Changed Xuan"
    assert contracts.digest(before["content"]) == before["sha256"]
    assert (
        "Original"
        in workspace.asset_diff(kind="prompt", asset_id="base", before=1, after=2)[
            "diff"
        ]
    )


@pytest.mark.parametrize(
    "failure",
    ["missing_variable", "unused_variable", "missing_ref", "cycle", "config_conflict"],
)
def test_invalid_preparation_fails_before_dispatch(workspace, failure):
    if failure == "cycle":
        save(
            workspace,
            "greeting",
            prompt("{{>self}}", references={"self": {"id": "greeting", "version": 1}}),
        )
    elif failure == "missing_ref":
        save(
            workspace,
            "greeting",
            prompt(
                "{{>missing}}", references={"missing": {"id": "absent", "version": 1}}
            ),
        )
    elif failure == "unused_variable":
        save(workspace, "greeting", prompt("Static"))
    elif failure == "config_conflict":
        save(workspace, "greeting", prompt(config={"temperature": 0}))
    else:
        save(workspace, "greeting", prompt("{{other}}"))
    with pytest.raises((ValueError, FileNotFoundError)):
        resolve(
            workspace, config={"temperature": 0} if failure == "config_conflict" else {}
        )
    assert workspace.objects("trial") == []


def test_multifile_skills_record_actual_loaded_and_supplied_bytes(workspace):
    save(workspace, "greeting", prompt())
    files = {
        "SKILL.md": "---\nname: test\n---\nUse references",
        "refs/data.json": '{"value": 0}',
        "scripts/tool.py": 'raise RuntimeError("not executed")',
    }
    save(
        workspace,
        "skill",
        {
            "type": "skill",
            "name": "Test",
            "folder": "",
            "tags": [],
            "files": files,
            "supply_files": ["SKILL.md", "refs/data.json"],
        },
    )
    resolved = resolve(workspace, skills=[{"id": "skill", "version": 1}])
    evidence = resolved["content"]["skills"][0]
    assert (
        "scripts/tool.py" in evidence["available"]
        and "scripts/tool.py" in evidence["loaded"]
    )
    assert "scripts/tool.py" not in evidence["supplied"]
    assert "not executed" not in resolved["content"]["messages"][0]["content"]
    assert (
        evidence["file_digests"]["refs/data.json"]
        == hashlib.sha256(files["refs/data.json"].encode()).hexdigest()
    )


@pytest.mark.parametrize(
    "path", ["../SKILL.md", "/SKILL.md", "a/../SKILL.md", "a\\SKILL.md"]
)
def test_archive_traversal_rejected_atomically(workspace, path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(path, "Untrusted resource")
    with pytest.raises(ValueError):
        workspace.import_skill(
            asset_id="bad",
            expected_version=0,
            name="bad",
            archive_base64=base64.b64encode(buffer.getvalue()).decode(),
            request_id="import",
        )
    assert workspace.assets(kind="skill") == []


def test_trial_admits_frozen_connections_without_provider_side_effects(workspace):
    save(workspace, "greeting", prompt())
    workspace.save_connection(
        connection_id="local",
        expected_version=0,
        content=connection(),
        request_id="connection",
    )
    trial = workspace.prepare_trial(
        name="A/B",
        variants=[
            {
                "name": "A",
                "prompt": {"id": "greeting", "version": 1},
                "variables": {"name": "Xuan"},
                "skills": [],
                "config": {},
                "connection": {"id": "local", "version": 1},
            }
        ],
        limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 30},
        request_id="trial",
    )
    assert trial["status"] == "prepared" and trial["dispatched"] == []
    request = admit(
        trial["variants"][0]["manifest"], trial["limits"], request_id="fixture"
    )
    assert (
        request.messages[0]["content"] == "Hello Xuan"
        and request.sampling.max_tokens == 128
    )


def test_unsupported_tools_and_structured_output_fail_during_admission(workspace):
    save(
        workspace,
        "greeting",
        prompt(
            config={
                "tools": [
                    {"type": "function", "function": {"name": "x", "parameters": {}}}
                ]
            }
        ),
    )
    workspace.save_connection(
        connection_id="local",
        expected_version=0,
        content=connection(),
        request_id="connection",
    )
    with pytest.raises(ValueError, match="tools"):
        workspace.prepare_trial(
            name="bad",
            variants=[
                {
                    "name": "A",
                    "prompt": {"id": "greeting", "version": 1},
                    "variables": {"name": "Xuan"},
                    "skills": [],
                    "config": {},
                    "connection": {"id": "local", "version": 1},
                }
            ],
            limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 30},
            request_id="trial",
        )
