"""The optional Apollo adapter runs its real workflow with a constructed model."""

import json
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

execution = pytest.importorskip("alphaapollo.execution")

from alphaapollo.workflows.setup import runtime  # noqa: E402 - optional dependency guards must run first
from alphadiana.benchmarks.aime.benchmark import AIMEBenchmark  # noqa: E402 - optional dependency guards must run first
from alphadiana.benchmarks.base import BenchmarkTask  # noqa: E402 - optional dependency guards must run first
from alphadiana.integrations.apollo.adapter import ApolloAgent  # noqa: E402 - optional dependency guards must run first
from alphadiana.results.artifacts import Artifacts  # noqa: E402 - optional dependency guards must run first
from alphadiana.results.store import ResultStore  # noqa: E402 - optional dependency guards must run first
from alphadiana.scorer.integer import IntegerAnswerScorer  # noqa: E402 - optional dependency guards must run first


def recipe(tmp_path):
    return {
        "version": 1,
        "workflow": {
            "version": 1, "name": "constructed-apollo-subject",
            "roles": [{"id": "solver", "target": "solver", "system_prompt": "Solve the public problem."}],
            "steps": [{"id": "solve", "kind": "agent", "role": "solver", "output": True}],
            "entry_step": "solve", "transitions": [],
        },
        "dataset": {"path": "never-read-private.jsonl", "format": "jsonl", "input_key": "question", "id_key": "task_id"},
        "runtimes": {"solver": {"type": "alphaapollo", "options": {
            "backend": {"type": "fake", "options": {"text": None}},
            "model": "constructed-model", "sampling": {"temperature": 0, "max_tokens": 64}, "max_turns": 1,
        }}},
        "verifiers": {}, "environment": {"type": "text_only", "options": {}},
        "output": {"directory": str(tmp_path / "unused-output"), "format": "jsonl"},
    }


def adapter(tmp_path, raw=None):
    config = tmp_path / "apollo.json"
    config.write_text(json.dumps(recipe(tmp_path) if raw is None else raw))
    agent = ApolloAgent()
    agent.setup({"config_path": config, "output_root": tmp_path / "solver"})
    return agent


def test_real_apollo_three_task_scoring_replay_and_public_input(tmp_path, monkeypatch):
    import alphaapollo

    assert "site-packages" in alphaapollo.__file__, "Use the frozen Apollo wheel, not a source override"
    original = runtime._FakeBackend.generate_batch
    calls = []
    unicode_answer = "no\u0085final\u2028answer\u2029here"
    answers = iter(["204", "205", unicode_answer])

    def generate(backend, requests):
        calls.extend(requests)
        return [replace(response, content=next(answers), usage={}) for response in original(backend, requests)]

    monkeypatch.setattr(runtime._FakeBackend, "generate_batch", generate)
    agent = adapter(tmp_path)
    store = ResultStore(str(tmp_path / "results"), "three-tasks")
    scorer = IntegerAnswerScorer()
    sentinel = "PRIVATE-HOLDOUT-SENTINEL-72135"
    benchmark = AIMEBenchmark()
    try:
        for number in range(3):
            task = BenchmarkTask(f"aime-{number}", "Compute the public expression.", "204", metadata={"reference_solution": sentinel})
            public = benchmark.public_task(task)
            response = agent.solve(public)
            score = scorer.score(task, response)
            store.append(task, response, score)
            assert response.token_usage == {}
            assert response.metadata["model_calls"] == 1
            assert response.metadata["tool_calls"] == 0
            assert response.metadata["apollo_status"] == "completed"
            envelope = response.response_json
            if number == 2:
                assert response.answer == unicode_answer
                assert response.trajectory[0]["content"] == unicode_answer
            assert envelope["workflow"]["steps"][0]["role"] == "solver"
            assert envelope["workflow"]["trajectory_refs"] == [envelope["trajectories"][0]["task_id"]]
            assert envelope["trajectories"][0]["turns"][0]["generation_response"]["usage"] == {}
            assert sentinel not in json.dumps(envelope)
        assert len(calls) == 3
        assert sentinel not in repr(calls)
        for path in (tmp_path / "solver").rglob("*"):
            if path.is_file():
                assert sentinel.encode() not in path.read_bytes()
        before = Path(store.path).read_bytes()
        records = Artifacts(store.path).rescore(scorer).records()
        assert [row["correct"] for row in records] == [True, False, None]
        assert len(calls) == 3 and Path(store.path).read_bytes() == before
    finally:
        agent.teardown()


def test_repeated_task_ids_have_separate_execution_evidence(tmp_path):
    agent = adapter(tmp_path)
    task = BenchmarkTask("same-id", "Public question", None)
    first, second = agent.solve(task), agent.solve(task)
    assert first.metadata["apollo_output_directory"] != second.metadata["apollo_output_directory"]
    assert first.response_json["workflow"]["input_id"] == second.response_json["workflow"]["input_id"] == "same-id"
    agent.teardown()
    with pytest.raises(RuntimeError, match="closed"):
        agent.solve(task)


def test_malformed_attachments_and_foreign_sandbox_fail_before_execution(tmp_path, monkeypatch):
    agent = adapter(tmp_path)
    monkeypatch.setattr(runtime._FakeBackend, "generate_batch", lambda *_: pytest.fail("model contacted"))
    with pytest.raises(ValueError, match="MIME"):
        agent.solve(BenchmarkTask("p", "public", None, attachments={"image": b"private"}))
    with pytest.raises(ValueError, match="sandbox"):
        agent.solve(BenchmarkTask("p", "public", None), sandbox=object())
    assert not (tmp_path / "solver").exists()
    assert agent.validate_experiment_config(SimpleNamespace(strict_isolation=True))
    agent.teardown()


def test_provider_failure_retains_original_type_and_closes_backend(tmp_path, monkeypatch):
    closed = []

    def fail(*_):
        raise TimeoutError("constructed provider timeout")

    monkeypatch.setattr(runtime._FakeBackend, "generate_batch", fail)
    monkeypatch.setattr(runtime._FakeBackend, "close", lambda backend: closed.append(backend))
    agent = adapter(tmp_path)
    with pytest.raises(TimeoutError, match="constructed") as observed:
        agent.solve(BenchmarkTask("p", "public", None))
    response = observed.value.partial_response
    assert response.answer is None and response.token_usage == {}
    assert response.metadata["apollo_status"] == "failed"
    assert response.response_json["workflow"] is None
    assert "partial_artifacts" in response.response_json
    assert len(closed) == 1 and not agent._active
    agent.teardown()


def test_cancel_stops_real_dispatch_and_releases_owned_backend(tmp_path, monkeypatch):
    started, release = threading.Event(), threading.Event()
    original = runtime._FakeBackend.generate_batch
    closed, errors = [], []

    def generate(backend, requests):
        started.set()
        assert release.wait(5)
        return original(backend, requests)

    monkeypatch.setattr(runtime._FakeBackend, "generate_batch", generate)
    monkeypatch.setattr(runtime._FakeBackend, "close", lambda backend: closed.append(backend))
    agent = adapter(tmp_path)

    def solve():
        try:
            agent.solve(BenchmarkTask("p", "public", None))
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=solve)
    thread.start()
    try:
        assert started.wait(5)
        agent.cancel()
        release.set()
        thread.join(5)
        assert not thread.is_alive()
        assert errors and "Stop requested" in str(errors[0])
        assert errors[0].partial_response.answer is None
        assert len(closed) == 1 and not agent._active
    finally:
        release.set()
        thread.join(5)
        agent.teardown()


def test_real_bounded_calculation_preserves_tool_id_result_and_final_55(tmp_path, monkeypatch):
    import hashlib
    from alphacore.generation.base import (
        BackendCapabilities, GenerationBackend, GenerationResponse, ToolCall,
    )

    workspace = tmp_path / "public-workspace"
    workspace.mkdir()
    content = b"A constructed public workspace.\n"
    (workspace / "public.txt").write_bytes(content)
    private = tmp_path / "gold.json"
    private.write_text("PROTECTED-TOOL-CANARY")
    raw = recipe(tmp_path)
    raw["workflow"]["roles"][0]["tools"] = ["calculate"]
    raw["runtimes"]["solver"]["options"]["max_turns"] = 2
    raw["environment"] = {"type": "local_readonly", "options": {
        "workspace_root": str(workspace), "files": {"public.txt": hashlib.sha256(content).hexdigest()}, "max_tool_calls": 1,
    }}
    requests, closed = [], []

    class Model(GenerationBackend):
        capabilities = BackendCapabilities(False, False, True, "remote_engine")

        def _generate_batch(self, batch):
            results = []
            for request in batch:
                requests.append(request)
                used_tool = request.messages[-1]["role"] == "tool"
                results.append(GenerationResponse(
                    request_id=request.request_id, group_id=request.group_id, sample_id=request.sample_id,
                    content="55" if used_tool else "",
                    tool_calls=() if used_tool else (ToolCall("calculate-55", "calculate", '{"operation":"add","left":21,"right":34}'),),
                    finish_reason="stop" if used_tool else "tool_calls",
                ))
            return results

        def close(self):
            closed.append(True)

    monkeypatch.setattr(runtime, "_build_backend", lambda *args, **kwargs: Model())
    agent = adapter(tmp_path, raw)
    try:
        response = agent.solve(BenchmarkTask("tool-55", "Compute 21 + 34 with calculate.", "55"))
        assert response.answer == "55"
        assert response.metadata["model_calls"] == 2 and response.metadata["tool_calls"] == 1
        assert len(closed) == 1 and len(requests) == 2
        calls = response.trajectory[0]["tool_calls"]
        assert calls[0]["id"] == "calculate-55" and calls[0]["tool"] == "calculate"
        result = response.trajectory[1]["tool_results"][0]
        assert result["tool_use_id"] == "calculate-55" and "55" in result["content"]
        assert result["is_error"] is False
        assert "PROTECTED-TOOL-CANARY" not in json.dumps(response.response_json)
        store = ResultStore(str(tmp_path / "results"), "tool-trace")
        task = BenchmarkTask("tool-55", "Compute 21 + 34 with calculate.", "55")
        store.append(task, response, IntegerAnswerScorer().score(task, response))
        normalized = next((tmp_path / "results").rglob("normalized_trace.json"))
        saved = json.loads(normalized.read_text())
        assert saved["steps"][0]["tool_calls"][0]["id"] == "calculate-55"
        assert saved["steps"][1]["tool_results"][0]["tool_use_id"] == "calculate-55"
    finally:
        agent.teardown()


def test_teardown_after_failed_setup_keeps_the_setup_error(tmp_path):
    raw = recipe(tmp_path)
    del raw["verifiers"]
    config = tmp_path / "apollo.json"
    config.write_text(json.dumps(raw))
    agent = ApolloAgent()
    with pytest.raises(Exception, match="verifiers"):
        agent.setup({"config_path": config, "output_root": tmp_path / "solver"})
    agent.cancel()
    agent.teardown()


@pytest.mark.parametrize("config", [None, {"config_path": ""}])
def test_cancel_and_teardown_are_safe_without_a_completed_setup(config):
    agent = ApolloAgent()
    agent.cancel()
    agent.teardown()
    with pytest.raises(ValueError):
        agent.setup(config)
    agent.cancel()
    agent.teardown()


def test_candidate_digest_must_match_the_frozen_file():
    import hashlib

    from alphadiana.harness.apollo.agent import _candidate_sha256

    source = "def run(x):\n    return x\n"
    digest = hashlib.sha256(source.encode()).hexdigest()

    def result(sha):
        output = SimpleNamespace(metadata={"candidate_artifact": {"sha256": sha}})
        return SimpleNamespace(
            final_answer=source, workflow_result=SimpleNamespace(output=output)
        )

    assert _candidate_sha256(result(digest)) == digest
    with pytest.raises(ValueError, match="differs from its frozen candidate"):
        _candidate_sha256(result("0" * 64))
    no_file = SimpleNamespace(
        final_answer=source, workflow_result=SimpleNamespace(output=None)
    )
    assert _candidate_sha256(no_file) is None
