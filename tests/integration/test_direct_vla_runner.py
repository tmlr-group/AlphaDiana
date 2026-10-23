"""Real Diana Runner and child process, with an explicitly synthetic worker.

These fixtures validate process/record plumbing, not simulator or policy parity.
The real native worker is never launched, and no GPU or model service is used.
"""

import json
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

import alphadiana as ad
from alphadiana.harness.direct_vla import agent as agent_module
from alphadiana.results.artifacts import Artifacts


@pytest.fixture
def synthetic_worker(tmp_path, monkeypatch):
    directory = tmp_path / "synthetic-worker"
    directory.mkdir()
    (directory / "worker.py").write_text(
        textwrap.dedent("""\
        import argparse
        import json
        import os
        from pathlib import Path
        import subprocess
        import sys
        import time

        parser = argparse.ArgumentParser()
        parser.add_argument("--request", required=True)
        parser.add_argument("--output", required=True)
        args = parser.parse_args()
        request = json.loads(Path(args.request).read_text())
        episode = request["episode"]
        mode = os.environ["DIANA_SYNTHETIC_WORKER_MODE"]
        child_info_path = os.environ.get("DIANA_SYNTHETIC_CHILD_INFO")
        if child_info_path:
            child_code = (
                "import json,os,signal,time; from pathlib import Path; "
                "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                f"Path({child_info_path!r}).write_text(json.dumps(dict(pid=os.getpid(),pgid=os.getpgrp()))); "
                f"Path({(child_info_path + '.ready')!r}).touch(); "
                "time.sleep(60)"
            )
            subprocess.Popen([sys.executable, "-c", child_code])
            deadline = time.monotonic() + 5
            while not Path(child_info_path + ".ready").exists():
                if time.monotonic() > deadline:
                    raise RuntimeError("synthetic child did not start")
                time.sleep(0.01)
        success = mode != "failure"
        result = {
            "schema_version": 1, "task_id": request["task_id"],
            "benchmark": episode["benchmark"], "task_name": episode["task_name"],
            "episode_index": episode["episode_index"], "seed": episode["seed"],
            "completed": True, "success": success,
            "stop_reason": "native_success" if success else "horizon",
            "action_count": 2 if success else episode["horizon"],
            "inference_count": 1,
            "fixture": "synthetic subprocess, not a simulator capture",
        }
        trace = {"fixture": "synthetic", "step": 1, "action": [0.0] * 7}
        (Path(request["record_dir"]) / "trace.jsonl").write_text(json.dumps(trace) + "\\n")
        if mode == "malformed":
            result["task_id"] = "wrong-task-identity"
        if mode == "deadline":
            result.update(completed=False, success=None, stop_reason="running")
        Path(args.output).write_text(json.dumps(result, indent=2) + "\\n")
        print("synthetic worker evidence written", flush=True)
        if mode == "nonzero":
            sys.exit(9)
        if mode == "deadline":
            time.sleep(30)
    """),
        encoding="utf-8",
    )
    monkeypatch.setattr(agent_module, "__file__", str(directory / "agent.py"))
    return directory


def execute(tmp_path, benchmark, mode, *, worker_environment=None, **runner_options):
    selection = (
        {"suites": ["libero_10_task"], "task_indices": [0]}
        if benchmark == "liberopro"
        else {"task_names": ["CloseBlenderLid"]}
    )
    return ad.runner(
        output_dir=str(tmp_path / "results"),
        run_id=f"synthetic-{benchmark}-{mode}",
        redo_all=True,
        task_retries=0,
        **runner_options,
    ).compute(
        data=ad.dataset(benchmark, seed=7, **selection),
        agent=ad.agent(
            "direct_vla",
            version="0.1",
            python_executable=sys.executable,
            episode_timeout_sec=2 if mode == "deadline" else 10,
            environment={
                "DIANA_SYNTHETIC_WORKER_MODE": mode,
                **(worker_environment or {}),
            },
            policy={
                "host": "127.0.0.1",
                "port": 8000,
                "checkpoint": "synthetic-fixture",
                "runtime_version": "fixture-1",
            },
        ),
        scorer=ad.scorer.create("native_episode"),
    )


def read_native_files(artifacts, record):
    episode_path = artifacts.file(record, "native_episode.json")
    trace_path = artifacts.file(record, "native_trace.jsonl")
    request_path = artifacts.file(record, "native_request.json")
    assert (
        episode_path is not None and trace_path is not None and request_path is not None
    )
    episode = json.loads(episode_path.read_text())
    trace = [json.loads(line) for line in trace_path.read_text().splitlines()]
    request = json.loads(request_path.read_text())
    assert episode["fixture"] == "synthetic subprocess, not a simulator capture"
    assert trace == [{"fixture": "synthetic", "step": 1, "action": [0.0] * 7}]
    assert request["task_id"] == record["task_id"]
    assert request["episode"] == record["task_metadata"]["robotics"]
    assert (
        "synthetic worker evidence written"
        in artifacts.file(record, "native_worker.log").read_text()
    )
    return episode


@pytest.mark.parametrize("benchmark", ["liberopro", "robocasa"])
@pytest.mark.parametrize("mode,success", [("success", True), ("failure", False)])
def test_direct_vla_real_runner_retains_native_outcome_and_original_sidecars(
    synthetic_worker,
    tmp_path,
    benchmark,
    mode,
    success,
):
    artifacts = execute(tmp_path, benchmark, mode)
    records = artifacts.records()
    assert len(records) == 1
    record = records[0]
    assert record["score_status"] == "valid_scored"
    assert record["correct"] is success
    assert record["predicted"] is success
    assert record["score"] == float(success)
    assert record["metadata"]["execution_mode"] == "direct_vla"
    assert record["task_metadata"]["execution_id"].isalnum()
    native = read_native_files(artifacts, record)
    assert record["response_json"] == native
    assert native["success"] is success
    assert record["trajectory"] == []
    assert record["reasoning_trajectory"] == []
    assert record["token_usage"] == {}
    assert record["token_entropy_stats"] == {}
    assert record["request_messages"] == []


@pytest.mark.parametrize(
    "mode,expected_message",
    [
        ("nonzero", "exited with status 9"),
        ("deadline", "deadline exceeded"),
        ("malformed", "does not match the scheduled task"),
    ],
)
def test_worker_failures_preserve_evidence_without_false_measured_zero(
    synthetic_worker,
    tmp_path,
    mode,
    expected_message,
):
    with pytest.raises(RuntimeError, match="no valid scored results"):
        execute(tmp_path, "liberopro", mode)
    artifacts = Artifacts(tmp_path / "results" / f"synthetic-liberopro-{mode}.jsonl")
    records = artifacts.records(latest=False)
    assert len(records) == 1
    record = records[0]
    assert record["score_status"] == "runtime_error"
    assert record["score"] is None
    assert record["correct"] is None
    assert record["predicted"] is None
    assert expected_message in record["error"]["error"]
    native = read_native_files(artifacts, record)
    if mode == "nonzero":
        assert native["success"] is True  # Exit failure overrides this untrusted claim.
        assert record["response_json"]["success"] is None
        assert record["response_json"]["completed"] is False
    elif mode == "deadline":
        assert native["completed"] is False
    else:
        assert native["task_id"] == "wrong-task-identity"


def test_invalid_runner_recipe_rejected_before_subprocess_or_output(
    tmp_path, monkeypatch
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("Invalid Runner configuration started a subprocess")

    monkeypatch.setattr(agent_module.subprocess, "Popen", forbidden_launch)
    with pytest.raises(ValueError, match="num_samples=1"):
        execute(tmp_path, "liberopro", "success", num_samples=2)
    assert not (tmp_path / "results").exists()


def _process_running(pid):
    status = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        text=True,
        capture_output=True,
        check=False,
    ).stdout.strip()
    return bool(status) and not status.startswith("Z")


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
@pytest.mark.parametrize("mode", ["success", "nonzero", "deadline"])
def test_worker_reclaims_descendants_after_every_exit(synthetic_worker, tmp_path, mode):
    child_info = tmp_path / "child.json"
    try:
        options = {
            "worker_environment": {"DIANA_SYNTHETIC_CHILD_INFO": str(child_info)}
        }
        if mode == "success":
            artifacts = execute(tmp_path, "liberopro", mode, **options)
            assert artifacts.records()[0]["score_status"] == "valid_scored"
        else:
            with pytest.raises(RuntimeError, match="no valid scored results"):
                execute(tmp_path, "liberopro", mode, **options)
        child = json.loads(child_info.read_text())
        deadline = time.monotonic() + 3
        while _process_running(child["pid"]) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not _process_running(child["pid"]), "worker left a live descendant"
    finally:
        # A failed assertion must not leave the test's own child running.
        if child_info.exists():
            child = json.loads(child_info.read_text())
            try:
                os.killpg(child["pgid"], signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_worker_cleanup_failure_preserves_evidence_without_a_score(
    synthetic_worker, tmp_path, monkeypatch
):
    stop_worker = agent_module.DirectVLAAgent._stop_worker

    def fail_cleanup(process):
        stop_worker(process)
        raise OSError("synthetic cleanup failure")

    monkeypatch.setattr(
        agent_module.DirectVLAAgent, "_stop_worker", staticmethod(fail_cleanup)
    )
    with pytest.raises(RuntimeError, match="no valid scored results"):
        execute(tmp_path, "liberopro", "success")
    artifacts = Artifacts(tmp_path / "results" / "synthetic-liberopro-success.jsonl")
    record = artifacts.records(latest=False)[0]
    assert record["score_status"] == "runtime_error"
    assert record["score"] is None
    assert "worker cleanup failed" in record["error"]["error"]
    assert read_native_files(artifacts, record)["success"] is True
    assert record["response_json"]["completed"] is False
