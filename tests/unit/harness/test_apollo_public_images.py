"""Public ALE images cross the real Apollo workflow without benchmark metadata."""

import hashlib
import json

import pytest

pytest.importorskip("alphaapollo.execution")
from alphaapollo.reasoning.agents import external
from alphaapollo.reasoning.agents.external_agent_runtime import ExternalRunOutcome
from alphadiana.benchmarks.base import BenchmarkTask

from .test_apollo_adapter import adapter, recipe

PNG = bytes.fromhex("89504e470d0a1a0a") + b"constructed-public-image"


def external_recipe(tmp_path, *, two_steps=False):
    raw = recipe(tmp_path)
    raw["environment"] = {"type": "none"}
    raw["runtimes"]["solver"] = {
        "type": "external",
        "options": {
            "agent": "fake",
            "model": "constructed",
            "reuse_workspace": True,
            "candidate_file": "solution.cpp",
            "workspace_root": str(tmp_path / "shared"),
        },
    }
    if two_steps:
        raw["workflow"]["steps"][0]["output"] = False
        raw["workflow"]["steps"].append(
            {"id": "revise", "kind": "agent", "role": "solver", "output": True}
        )
        raw["workflow"]["transitions"] = [{"source": "solve", "target": "revise"}]
    return raw


def task(key="image_1"):
    return BenchmarkTask(
        "ale_bench_ahc001",
        "Public official statement.",
        "PRIVATE-GOLD-SENTINEL",
        metadata={"private_seeds": "PRIVATE-SEEDS-SENTINEL"},
        attachments={key: PNG, key + "_mime": b"image/png"},
    )


def install_session(monkeypatch, action=None):
    calls, closed = [], []

    class Session:
        def run(self, task, *, workspace):
            calls.append((task, workspace))
            manifest = json.loads(task.prompt.split("public attachment manifest:\n")[1])
            assert len(manifest) == 1
            assert (workspace / manifest[0]["path"]).read_bytes() == PNG
            assert "PRIVATE-" not in task.prompt
            assert "PRIVATE-" not in repr(task.metadata)
            assert not task.task_payload
            if action is not None:
                action(workspace, manifest)
            (workspace / "solution.cpp").write_text("int main() { return 0; }")
            return ExternalRunOutcome("Saved solution.")

        def close(self):
            closed.append(self)

    monkeypatch.setattr(external, "session_factory", lambda *a, **k: Session)
    return calls, closed


@pytest.mark.parametrize("key", ["image_1", "../../solution.cpp", "/absolute/image"])
def test_public_images_reach_unique_workspace_and_leave_no_private_inputs(
    tmp_path, monkeypatch, key
):
    calls, closed = install_session(monkeypatch)
    agent = adapter(tmp_path, external_recipe(tmp_path))
    original = agent._config
    try:
        first = agent.solve(task(key))
        second = agent.solve(task(key))
        assert first.answer == second.answer == "int main() { return 0; }"
        assert first.metadata["public_images"][0]["id"] == key
        assert first.metadata["public_images"][0]["mime_type"] == "image/png"
        assert (
            first.metadata["public_images"][0]["sha256"]
            == hashlib.sha256(PNG).hexdigest()
        )
        assert calls[0][1] != calls[1][1]
        assert all(not workspace.exists() for _, workspace in calls)
        assert len(closed) >= 2
        assert agent._config is original
        assert (
            str(tmp_path / "shared")
            == agent._config.runtimes["solver"].options["workspace_root"]
        )
        assert "PRIVATE-" not in json.dumps(first.response_json)
        assert not (tmp_path / "solution.cpp").exists()
    finally:
        agent.teardown()


def test_public_asset_cleanup_when_solver_raises(tmp_path, monkeypatch):
    def fail(workspace, manifest):
        raise TimeoutError("constructed provider failure")

    calls, closed = install_session(monkeypatch, fail)
    agent = adapter(tmp_path, external_recipe(tmp_path))
    try:
        with pytest.raises(TimeoutError, match="constructed provider failure"):
            agent.solve(task())
        assert calls and not calls[0][1].exists()
        assert closed and not agent._active
    finally:
        agent.teardown()


def test_modified_public_image_is_rejected_before_a_second_agent_call(
    tmp_path, monkeypatch
):
    def mutate(workspace, manifest):
        image = workspace / manifest[0]["path"]
        image.chmod(0o600)
        image.write_bytes(b"x" * len(PNG))

    calls, _ = install_session(monkeypatch, mutate)
    agent = adapter(tmp_path, external_recipe(tmp_path, two_steps=True))
    try:
        with pytest.raises(ValueError, match="changed between"):
            agent.solve(task())
        assert len(calls) == 1 and not calls[0][1].exists()
    finally:
        agent.teardown()


@pytest.mark.parametrize(
    "attachments",
    [
        {"image_1": PNG},
        {"image_1": None, "image_1_mime": b"image/png"},
        {"image_1": PNG, "image_1_mime": b"application/pdf"},
        {"image_1_mime": b"image/png"},
    ],
)
def test_bad_attachments_fail_before_external_resources(
    tmp_path, monkeypatch, attachments
):
    calls, _ = install_session(monkeypatch)
    agent = adapter(tmp_path, external_recipe(tmp_path))
    try:
        with pytest.raises(ValueError):
            agent.solve(BenchmarkTask("task", "public", None, attachments=attachments))
        assert calls == []
        assert not (tmp_path / "solver").exists()
    finally:
        agent.teardown()


def test_older_text_only_provider_remains_usable_and_images_fail_clearly(
    tmp_path, monkeypatch
):
    import alphaapollo.execution as execution

    original = execution.execute_problem

    def old_execute(config, *, task_id, problem, output_dir, control=None):
        return original(
            config,
            task_id=task_id,
            problem=problem,
            output_dir=output_dir,
            control=control,
        )

    monkeypatch.setattr(execution, "execute_problem", old_execute)
    agent = adapter(tmp_path)
    try:
        result = agent.solve(BenchmarkTask("text-only", "Public expression", None))
        assert result.metadata["apollo_status"] == "completed"
        with pytest.raises(RuntimeError, match="workspace_binding support"):
            agent.solve(task())
    finally:
        agent.teardown()
