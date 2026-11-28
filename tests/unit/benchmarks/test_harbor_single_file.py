"""Harbor task bindings, original reward formats and Podman command ownership."""

import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks import harbor_single_file as sky_harbor
from alphadiana.benchmarks.harbor_single_file import podman


@pytest.fixture
def harbor(tmp_path):
    root = tmp_path / "original task"
    files = {
        "instruction.md": "Write a Python sorting function.",
        "task.toml": "[agent]\ntimeout_sec = 12\n[verifier]\ntimeout_sec = 47\n",
        "environment/Dockerfile": "FROM local-base\n",
        "tests/test.sh": "#!/bin/sh\nexit 0\n",
        "solution/solve.sh": "private reference solution\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return {
        "id": "ordering",
        "task_dir": str(root),
        "task_tree_sha256": sky_harbor.harbor_task_tree_sha256(root),
        "image_id": "sha256:" + "c" * 64,
        "solution_path": "/app/solution.py",
        "language": "python",
    }



def test_module_command_prints_original_task_digest(harbor, monkeypatch, capsys):
    module_path = "alphadiana.benchmarks.harbor_single_file"
    monkeypatch.setattr(sys, "argv", [module_path, harbor["task_dir"]])
    runpy.run_module(module_path, run_name="__main__")
    assert capsys.readouterr().out == harbor["task_tree_sha256"] + "\n"


def test_preserves_instructions_and_exposes_one_public_source_file(harbor, monkeypatch):
    benchmark = sky_harbor.SkyHarborBenchmark()
    task = benchmark.load_tasks({"tasks": [harbor]})[0]
    public = benchmark.public_task(task)
    assert public.task_id == "sky_harbor_ordering"
    assert public.problem.startswith("Write a Python sorting function.")
    assert "/app/solution.py" in public.problem
    assert "private reference solution" not in public.problem
    assert public.metadata == {}
    assert public.ground_truth is None
    assert task.metadata["verifier_timeout_seconds"] == 47
    calls = []
    monkeypatch.setattr(sky_harbor, "inspect_image", lambda *args: calls.append(args))

    def fake_evaluation(*args):
        calls.append(args)
        return podman.HarborOutcome(0.0, {"samples": 3}, "reward.txt", 4)

    monkeypatch.setattr(sky_harbor, "evaluate", fake_evaluation)
    scorer = sky_harbor.SkyHarborScorer()
    scorer.setup({})
    scorer.validate_task(task)
    scored = scorer.score(
        task, SimpleNamespace(answer="42", raw_output="```py\nprint(42)\n```")
    )
    assert calls[0] == (harbor["image_id"],)
    assert calls[1][1:] == (harbor["image_id"], "/app/solution.py", "print(42)\n", 47)
    assert scored.score == 0.0
    assert scored.correct is None
    assert scored.metadata["metrics"] == {"combined_score": 0.0, "samples": 3}
    assert scored.metadata["verifier_isolation"] == "shared_candidate_container"
    assert scored.metadata["test_exit_code"] == 4


@pytest.mark.parametrize(
    "destination",
    ["/tests/test.py", "/logs/verifier/reward.py", "/app/../x.py", "/app/x.rs"],
)
def test_denies_private_or_inconsistent_destination(harbor, destination):
    with pytest.raises(ValueError, match="canonical solution_path"):
        sky_harbor.SkyHarborBenchmark().load_tasks(
            {"tasks": [{**harbor, "solution_path": destination}]}
        )


def test_tree_digest_rechecks_original_test_bytes(harbor, tmp_path):
    benchmark = sky_harbor.SkyHarborBenchmark()
    task = benchmark.load_tasks({"tasks": [harbor]})[0]
    original = tmp_path / "original task/tests/test.sh"
    original.write_text("changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        sky_harbor.SkyHarborScorer().validate_task(task)
    original.unlink()
    original.symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="regular files"):
        benchmark.load_tasks({"tasks": [harbor]})


def test_original_rewards_prefer_json_and_accept_nonzero_exit(
    harbor, tmp_path, monkeypatch
):
    arguments_seen = []

    def check_command(command, **kwargs):
        arguments_seen.append((command, kwargs))
        if command[1:3] == ["container", "inspect"]:
            return SimpleNamespace(stdout="[]")
        if command[-2:-1] == ["/logs/verifier/reward.json"]:
            return SimpleNamespace(
                stdout='{"score": 0.6, "cases": 4, "combined_score": 999}'
            )
        if "chmod +x" in command[-1]:
            return SimpleNamespace(stdout="3\n")
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(podman.subprocess, "run", check_command)
    outcome = podman.evaluate(
        tmp_path, harbor["image_id"], "/app/solution.py", "pass\n", 47
    )
    assert outcome == podman.HarborOutcome(0.6, {"cases": 4}, "reward.json", 3)
    startup, inspect, setup, upload, inject, test, reward, cleanup = [
        command for command, _ in arguments_seen
    ]
    assert {
        "--network=none",
        "--pull=never",
        "--http-proxy=false",
        "--image-volume=ignore",
        "--default-mounts-file=/dev/null",
    } <= set(startup)
    assert not {"--mount", "-v", "--privileged", "--env"} & set(startup)
    owner = startup[startup.index("--name") + 1]
    assert inspect[-1] == owner
    assert "rm -f /logs/verifier/reward.txt /logs/verifier/reward.json" in setup[-1]
    assert upload == ["podman", "cp", str(tmp_path / "tests"), owner + ":/tests"]
    assert (
        inject[-1] == "/app/solution.py" and arguments_seen[4][1]["input"] == "pass\n"
    )
    assert "/tests/test.sh" in test[-1] and arguments_seen[5][1]["timeout"] == 47
    assert reward[-2] == "/logs/verifier/reward.json"
    assert cleanup == ["podman", "rm", "--force", "--ignore", owner]


@pytest.mark.parametrize(
    "reward_json", ["{oops", '{"reward": "NaN"}', "[]", '{"count": 3}']
)
def test_invalid_json_can_use_valid_text_without_fabricating_zero(
    monkeypatch, reward_json
):
    def read(_, *args, **kwargs):
        return reward_json if args[-2].endswith(".json") else "0.25\n"

    monkeypatch.setattr(podman, "_podman", read)
    assert podman._read_reward("container", 0) == podman.HarborOutcome(
        0.25, {}, "reward.txt", 0
    )
    monkeypatch.setattr(podman, "_podman", lambda *a, **kw: "NaN")
    with pytest.raises(
        podman.SkyHarborEvaluationError, match="without a finite reward"
    ):
        podman._read_reward("container", 1)


@pytest.mark.parametrize("failure_stage", ["run", "cp", "test"])
def test_runtime_failure_reaps_exact_container(
    tmp_path, harbor, monkeypatch, failure_stage
):
    commands = []

    def execute(command, **kwargs):
        commands.append(command)
        if command[1:3] == ["container", "inspect"]:
            return SimpleNamespace(stdout="null")
        if (
            command[1] == failure_stage
            or failure_stage == "test"
            and "chmod +x" in command[-1]
        ):
            raise subprocess.TimeoutExpired(command[1], 5)
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(podman.subprocess, "run", execute)
    with pytest.raises(podman.SkyHarborEvaluationError, match="exceeded"):
        podman.evaluate(tmp_path, harbor["image_id"], "/app/solution.py", "pass\n", 5)
    owner = commands[0][commands[0].index("--name") + 1]
    assert commands[-1] == ["podman", "rm", "--force", "--ignore", owner]


def test_refuses_ambient_host_mount_before_upload(tmp_path, harbor, monkeypatch):
    commands = []

    def execute(command, **kwargs):
        commands.append(command)
        if command[1:3] == ["container", "inspect"]:
            return SimpleNamespace(
                stdout='[{"Type":"bind","Destination":"/unexpected"}]'
            )
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(podman.subprocess, "run", execute)
    with pytest.raises(podman.SkyHarborEvaluationError, match="unexpected mount"):
        podman.evaluate(tmp_path, harbor["image_id"], "/app/solution.py", "pass\n", 5)
    assert [command[1] for command in commands] == ["run", "container", "rm"]
