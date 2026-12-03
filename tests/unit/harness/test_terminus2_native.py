"""Harbor-free Terminus command loop and persistent-shell behavior."""

import json
import os
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.sandboxes.terminal_bench2 import VerifierResult
from alphadiana.harness.terminus2.native import Terminus2NativeAgent
from alphadiana.harness.terminus2.persistent_shell import PersistentShell


def _config(**overrides):
    return {
        "model": "fixture-model",
        "api_base": "http://model.invalid/v1",
        "api_key": "fixture",
        "container_engine": "docker",
        "podman_runtime": object(),
        "max_turns": 4,
        "max_commands": 4,
        **overrides,
    }


def _runtime(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    task_file = work / "TASK.md"
    task_file.write_text("fixture task")
    return SimpleNamespace(
        task=BenchmarkTask(
            "tb2_fixture",
            "Complete fixture",
            "1",
            metadata={"timeout_sec": 900.0},
        ),
        docker_image="sha256:" + "a" * 64,
        container_engine="docker",
        container_id="container",
        logs_dir=tmp_path / "logs",
        workdir=work,
        helper_paths={"task": task_file},
    )


class FakeShell:
    def __init__(self):
        self.commands = []
        self.closed = False

    def run(self, keystrokes, *, duration=1.0):
        self.commands.append((keystrokes, duration))
        if keystrokes.startswith("pwd"):
            return "/app"
        if keystrokes.startswith("ls"):
            return "file.txt"
        return "command output"

    def close(self):
        self.closed = True


class FakeClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.messages = []

    def _create(self, *, model, messages, **kwargs):
        del model, kwargs
        self.messages.append(list(messages))
        content = next(self.responses)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3, total_tokens=8),
        )


def test_native_terminus_runs_commands_confirms_completion_and_verifies(
    tmp_path, monkeypatch
):
    agent = Terminus2NativeAgent()
    agent.setup(_config(system_prompt="Use the supplied public evidence only."))
    runtime = _runtime(tmp_path)
    shell = FakeShell()
    client = FakeClient(
        [
            json.dumps(
                {
                    "analysis": "inspect",
                    "plan": "write",
                    "commands": [{"keystrokes": "printf ok\n", "duration": 0.1}],
                    "task_complete": True,
                }
            ),
            json.dumps(
                {
                    "analysis": "done",
                    "plan": "grade",
                    "commands": [],
                    "task_complete": True,
                }
            ),
        ]
    )
    verifier = VerifierResult("passed", "1", "ok", "/reward", "/verifier")
    monkeypatch.setattr(agent, "_prepare_runtime", lambda *args, **kwargs: runtime)
    monkeypatch.setattr(agent, "_open_shell", lambda _runtime: shell)
    monkeypatch.setattr(agent, "_get_client", lambda: client)
    verifier_calls = []
    monkeypatch.setattr(
        agent,
        "_run_verifier_and_read_reward",
        lambda *args, **kwargs: verifier_calls.append(kwargs) or verifier,
    )
    monkeypatch.setattr(agent, "_cleanup_runtime", lambda _runtime: None)

    response = agent.solve(runtime.task)

    assert response.answer == "1"
    assert response.finish_reason == "stop"
    assert response.token_usage == {
        "prompt_tokens": 10,
        "completion_tokens": 6,
        "total_tokens": 16,
    }
    assert response.metadata["runner"] == "terminus2_native"
    assert response.metadata["stop_reason"] == "task_complete"
    assert response.metadata["budget"]["turns"] == 2
    assert response.metadata["budget"]["commands"] == 1
    assert "Use the supplied public evidence only." in response.system_prompt
    assert response.system_prompt.startswith("You solve command-line tasks")
    assert shell.commands == [
        ("pwd\n", 0.2),
        ("ls -la\n", 0.2),
        ("printf ok\n", 0.1),
    ]
    assert shell.closed is True
    assert "terminus_trajectory.json" in response.workspace_file_contents
    assert verifier_calls == [{"timeout_sec": 900}]


def test_native_terminus_command_limit_runs_no_overflow_batch_and_grades(
    tmp_path, monkeypatch
):
    agent = Terminus2NativeAgent()
    agent.setup(_config(max_turns=2, max_commands=1))
    runtime = _runtime(tmp_path)
    shell = FakeShell()
    client = FakeClient(
        [
            json.dumps(
                {
                    "analysis": "two calls",
                    "plan": "inspect",
                    "commands": [
                        {"keystrokes": "pwd\n", "duration": 0.1},
                        {"keystrokes": "ls\n", "duration": 0.1},
                    ],
                }
            )
        ]
    )
    verifier = VerifierResult("tests", "0", "ok", "/reward", "/verifier")
    monkeypatch.setattr(agent, "_prepare_runtime", lambda *args, **kwargs: runtime)
    monkeypatch.setattr(agent, "_open_shell", lambda _runtime: shell)
    monkeypatch.setattr(agent, "_get_client", lambda: client)
    monkeypatch.setattr(
        agent, "_run_verifier_and_read_reward", lambda *args, **kwargs: verifier
    )
    monkeypatch.setattr(agent, "_cleanup_runtime", lambda _runtime: None)

    response = agent.solve(runtime.task)

    assert response.answer == "0"
    assert response.metadata["stop_reason"] == "command_limit"
    assert response.metadata["budget"]["commands"] == 0
    assert shell.commands == [("pwd\n", 0.2), ("ls -la\n", 0.2)]


def test_native_terminus_command_timeout_still_runs_official_verifier(
    tmp_path, monkeypatch
):
    agent = Terminus2NativeAgent()
    agent.setup(_config(max_turns=4, max_commands=4))
    runtime = _runtime(tmp_path)

    class TimeoutShell(FakeShell):
        def run(self, keystrokes, *, duration=1.0):
            if keystrokes == "sleep 999\n":
                self.commands.append((keystrokes, duration))
                raise TimeoutError("Terminal command exceeded 120.0s")
            return super().run(keystrokes, duration=duration)

    shell = TimeoutShell()
    client = FakeClient(
        [
            json.dumps(
                {
                    "analysis": "run",
                    "plan": "inspect",
                    "commands": [
                        {"keystrokes": "sleep 999\n", "duration": 0.1},
                        {"keystrokes": "printf skipped\n", "duration": 0.1},
                    ],
                }
            )
        ]
    )
    verifier = VerifierResult("failed", "0", "ok", "/reward", "/verifier")
    calls = []
    monkeypatch.setattr(agent, "_prepare_runtime", lambda *args, **kwargs: runtime)
    monkeypatch.setattr(agent, "_open_shell", lambda _runtime: shell)
    monkeypatch.setattr(agent, "_get_client", lambda: client)
    monkeypatch.setattr(
        agent,
        "_run_verifier_and_read_reward",
        lambda *args, **kwargs: calls.append(kwargs) or verifier,
    )
    monkeypatch.setattr(agent, "_cleanup_runtime", lambda _runtime: None)

    response = agent.solve(runtime.task)

    assert response.answer == "0"
    assert response.finish_reason == "length"
    assert response.metadata["stop_reason"] == "command_timeout"
    assert calls == [{"timeout_sec": 900}]
    assert shell.closed is True
    assert shell.commands == [
        ("pwd\n", 0.2),
        ("ls -la\n", 0.2),
        ("sleep 999\n", 0.1),
    ]


def test_native_terminus_solver_timeout_still_runs_official_verifier(
    tmp_path, monkeypatch
):
    agent = Terminus2NativeAgent()
    agent.setup(_config(timeout_sec=1))
    runtime = _runtime(tmp_path)
    shell = FakeShell()

    class TimeoutClient(FakeClient):
        def __init__(self):
            super().__init__([])
            self.timeouts = []

        def _create(self, *, timeout, **kwargs):
            self.timeouts.append(timeout)
            raise TimeoutError("provider request exceeded rollout deadline")

    client = TimeoutClient()
    verifier = VerifierResult("failed", "0", "ok", "/reward", "/verifier")
    calls = []
    monkeypatch.setattr(agent, "_prepare_runtime", lambda *args, **kwargs: runtime)
    monkeypatch.setattr(agent, "_open_shell", lambda _runtime: shell)
    monkeypatch.setattr(agent, "_get_client", lambda: client)
    monkeypatch.setattr(
        agent,
        "_run_verifier_and_read_reward",
        lambda *args, **kwargs: calls.append(kwargs) or verifier,
    )
    monkeypatch.setattr(agent, "_cleanup_runtime", lambda _runtime: None)

    response = agent.solve(runtime.task)

    assert response.answer == "0"
    assert response.finish_reason == "length"
    assert response.metadata["stop_reason"] == "solver_timeout"
    assert 0 < client.timeouts[0] <= 1
    assert calls == [{"timeout_sec": 900}]
    assert shell.closed is True


def test_native_terminus_remaining_context_uses_tokenizer_budget(tmp_path, monkeypatch):
    agent = Terminus2NativeAgent()
    agent.setup(
        _config(
            context_limit=64000,
            output_budget="remaining_context",
            compaction_reserve_tokens=384,
            max_tokens=None,
            temperature=1.0,
            top_p=0.95,
            top_k=20,
            enable_thinking=True,
            seed=2,
        )
    )
    runtime = _runtime(tmp_path)
    shell = FakeShell()

    class TokenizedClient(FakeClient):
        def __init__(self):
            super().__init__(
                [
                    json.dumps(
                        {
                            "analysis": "done",
                            "plan": "grade",
                            "commands": [],
                            "task_complete": True,
                        }
                    )
                ]
            )
            self.tokenize_body = None
            self.request_max_tokens = None
            self.request_kwargs = None

        def _create(self, *, model, messages, max_tokens, timeout, **kwargs):
            del model, messages, timeout
            self.request_max_tokens = max_tokens
            self.request_kwargs = kwargs
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(
                                {
                                    "analysis": "done",
                                    "plan": "grade",
                                    "commands": [],
                                    "task_complete": True,
                                }
                            )
                        )
                    )
                ],
                usage=SimpleNamespace(
                    prompt_tokens=5, completion_tokens=3, total_tokens=8
                ),
            )

    class TokenizeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"count": 40, "max_model_len": 131072}

    class TokenizeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def post(self, url, *, json, headers):
            client.tokenize_body = json
            client.tokenize_url = url
            client.tokenize_headers = headers
            return TokenizeResponse()

    client = TokenizedClient()
    verifier = VerifierResult("passed", "1", "ok", "/reward", "/verifier")
    monkeypatch.setattr(agent, "_prepare_runtime", lambda *args, **kwargs: runtime)
    monkeypatch.setattr(agent, "_open_shell", lambda _runtime: shell)
    monkeypatch.setattr(agent, "_get_client", lambda: client)
    monkeypatch.setattr(
        "alphadiana.harness.terminus2.native.httpx.Client",
        lambda **kwargs: TokenizeClient(),
    )
    monkeypatch.setattr(
        agent, "_run_verifier_and_read_reward", lambda *args, **kwargs: verifier
    )
    monkeypatch.setattr(agent, "_cleanup_runtime", lambda _runtime: None)

    response = agent.solve(runtime.task)

    assert response.answer == "1"
    assert client.request_max_tokens == 63576
    assert client.request_kwargs == {
        "temperature": 1.0,
        "top_p": 0.95,
        "seed": 2,
        "extra_body": {
            "top_k": 20,
            "chat_template_kwargs": {"enable_thinking": True},
        },
    }
    assert client.tokenize_body["add_generation_prompt"] is True
    assert client.tokenize_url.endswith("/tokenize")
    assert client.tokenize_headers["Authorization"] == "Bearer fixture"


def test_native_terminus_disables_sdk_retry_budget_multiplication(monkeypatch):
    captured = {}

    class Client:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("openai.OpenAI", Client)
    agent = Terminus2NativeAgent()
    agent.setup(_config())
    agent._get_client()
    assert captured["max_retries"] == 0


@pytest.mark.skipif(os.name == "nt", reason="persistent pipe shell is tested on POSIX")
def test_persistent_shell_preserves_process_state(tmp_path):
    shell = PersistentShell(
        ["bash", "--noprofile", "--norc"],
        cwd=tmp_path,
        env=os.environ.copy(),
        timeout=3,
    )
    try:
        shell.run("export TERMINUS_TEST_VALUE=kept\n", duration=0.5)
        output = shell.run('printf "%s" "$TERMINUS_TEST_VALUE"\n', duration=0.5)
    finally:
        shell.close()
    assert output == "kept"


@pytest.mark.skipif(os.name == "nt", reason="persistent pipe shell is tested on POSIX")
def test_persistent_shell_duration_is_not_a_hard_command_deadline(tmp_path):
    shell = PersistentShell(
        ["bash", "--noprofile", "--norc"],
        cwd=tmp_path,
        env=os.environ.copy(),
        timeout=3,
    )
    try:
        output = shell.run("sleep 0.2; printf 'finished\\n'\n", duration=0.01)
    finally:
        shell.close()
    assert output == "finished"


@pytest.mark.skipif(os.name == "nt", reason="persistent pipe shell is tested on POSIX")
def test_persistent_shell_timeout_interrupts_the_active_command(tmp_path):
    shell = PersistentShell(
        ["bash", "--noprofile", "--norc"],
        cwd=tmp_path,
        env=os.environ.copy(),
        timeout=0.2,
    )
    try:
        with pytest.raises(TimeoutError, match="exceeded"):
            shell.run("sleep 30\n")
    finally:
        shell.close()
