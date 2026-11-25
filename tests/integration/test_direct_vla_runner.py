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
        stream = request["stream"]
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
        identity = {key: stream[key] for key in ("benchmark", "suite", "task_name", "seed")}
        episodes = []
        # A mid-stream failure ends the real worker's loop after episode 1.
        count = min(stream["episode_count"], 2) if mode == "midstream" else stream["episode_count"]
        for index in range(count):
            success = mode != "failure" and not (mode == "alternate" and index % 2)
            episodes.append({
                "schema_version": 2, **identity, "episode_index": index,
                "completed": True, "success": success,
                "stop_reason": "native_success" if success else "horizon",
                "action_count": 2 if success else stream["horizon"],
                "settling_action_count": 0, "inference_count": 1, "elapsed_seconds": 0.5,
            })
            directory = Path(request["record_dir"]) / f"episode-{index:03d}"
            directory.mkdir()
            trace = {"fixture": "synthetic", "episode": index, "action": [0.0] * 7}
            (directory / "trace.jsonl").write_text(json.dumps(trace) + "\\n")
        if mode == "malformed":
            episodes[0]["suite"] = "wrong-suite"
        if mode == "deadline":
            episodes[0].update(completed=False, success=None, stop_reason="running")
        failed = {"completed": False, "success": None}
        if mode == "midstream":
            episodes[1].update(failed, stop_reason="error", error="RuntimeError: constructed")
        if mode == "invalid":
            episodes[1].update(
                failed, stop_reason="invalid", error="InvalidEpisode: constructed settling"
            )
        result = {
            "schema_version": 2, **identity, "episode_count": stream["episode_count"],
            "completed": mode not in ("deadline", "midstream"), "episodes": episodes,
            "fixture": "synthetic subprocess, not a simulator capture",
        }
        if mode == "midstream":
            result["error"] = "episode 1: RuntimeError: constructed"
        Path(args.output).write_text(json.dumps(result, indent=2) + "\\n")
        print("synthetic worker evidence written", flush=True)
        if mode == "nonzero":
            sys.exit(9)
        if mode == "midstream":
            sys.exit(1)
        if mode == "deadline":
            time.sleep(30)
    """),
        encoding="utf-8",
    )
    monkeypatch.setattr(agent_module, "__file__", str(directory / "agent.py"))
    return directory


def execute(
    tmp_path, benchmark, mode, *, episodes=1, worker_environment=None, **runner_options
):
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
        data=ad.dataset(benchmark, seed=7, episodes=episodes, **selection),
        agent=ad.agent(
            "direct_vla",
            version="0.1",
            python_executable=sys.executable,
            timeout=2 if mode == "deadline" else 10,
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
    """Return the worker's result for this record's episode after checking its sidecars."""
    episode = record["task_metadata"]["robotics"]
    index = episode["episode_index"]
    stream_path = artifacts.file(record, "native_stream.json")
    trace_path = artifacts.file(record, f"native_episode-{index:03d}/trace.jsonl")
    request_path = artifacts.file(record, "native_request.json")
    assert (
        stream_path is not None and trace_path is not None and request_path is not None
    )
    stream = json.loads(stream_path.read_text())
    trace = [json.loads(line) for line in trace_path.read_text().splitlines()]
    request = json.loads(request_path.read_text())
    assert stream["fixture"] == "synthetic subprocess, not a simulator capture"
    assert trace == [{"fixture": "synthetic", "episode": index, "action": [0.0] * 7}]
    assert request["stream"] == {
        k: v for k, v in episode.items() if k != "episode_index"
    }
    assert (
        "synthetic worker evidence written"
        in artifacts.file(record, "native_worker.log").read_text()
    )
    return stream["episodes"][index]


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
        ("nonzero", "exited 9"),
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
        assert native["suite"] == "wrong-suite"


def test_stream_records_each_episode_with_only_its_own_evidence(
    synthetic_worker, tmp_path
):
    artifacts = execute(tmp_path, "liberopro", "alternate", episodes=3)
    records = artifacts.records()
    assert [record["task_id"][-11:] for record in records] == [
        "episode-000",
        "episode-001",
        "episode-002",
    ]
    assert [record["score_status"] for record in records] == ["valid_scored"] * 3
    assert [record["score"] for record in records] == [1.0, 0.0, 1.0]
    for index, record in enumerate(records):
        assert read_native_files(artifacts, record)["episode_index"] == index
        traces = [
            name
            for name in record["artifact_manifest"]["files"]
            if name.endswith("trace.jsonl")
        ]
        assert traces == [f"native_episode-{index:03d}/trace.jsonl"]


def test_failed_stream_leaves_every_episode_unscored(synthetic_worker, tmp_path):
    with pytest.raises(RuntimeError, match="no valid scored results"):
        execute(tmp_path, "liberopro", "nonzero", episodes=2)
    artifacts = Artifacts(tmp_path / "results" / "synthetic-liberopro-nonzero.jsonl")
    records = artifacts.records(latest=False)
    assert [record["score_status"] for record in records] == ["runtime_error"] * 2
    assert all("exited 9" in record["error"]["error"] for record in records)
    assert [read_native_files(artifacts, record)["success"] for record in records] == [
        True,
        True,
    ]
    # Rescoring keeps every failed episode unscored instead of aborting.
    rescored = artifacts.rescore(ad.scorer.create("native_episode"))
    assert [record["score_status"] for record in rescored.records()] == [
        "runtime_error"
    ] * 2


def test_mid_stream_failure_leaves_completed_episodes_unscored(
    synthetic_worker, tmp_path
):
    with pytest.raises(RuntimeError, match="no valid scored results"):
        execute(tmp_path, "liberopro", "midstream", episodes=3)
    artifacts = Artifacts(tmp_path / "results" / "synthetic-liberopro-midstream.jsonl")
    records = artifacts.records(latest=False)
    assert [record["score_status"] for record in records] == ["runtime_error"] * 3
    assert read_native_files(artifacts, records[0])["completed"] is True
    assert records[0]["response_json"]["success"] is None
    assert records[2]["response_json"]["error"] == "episode did not run"
    assert not any(
        name.startswith("native_episode-002/")
        for name in records[2]["artifact_manifest"]["files"]
    )


def test_invalid_episode_is_unscored_while_its_stream_is_scored(
    synthetic_worker, tmp_path
):
    artifacts = execute(tmp_path, "liberopro", "invalid", episodes=3)
    records = artifacts.records()
    assert [record["score_status"] for record in records] == [
        "valid_scored",
        "runtime_error",
        "valid_scored",
    ]
    assert "constructed settling" in records[1]["error"]["error"]
    rescored = artifacts.rescore(ad.scorer.create("native_episode"))
    assert [record["score_status"] for record in rescored.records()] == [
        "valid_scored",
        "runtime_error",
        "valid_scored",
    ]


def test_invalid_runner_recipe_rejected_before_subprocess_or_output(
    tmp_path, monkeypatch
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("Invalid Runner configuration started a subprocess")

    monkeypatch.setattr(agent_module, "run_native", forbidden_launch)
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
    run_native = agent_module.run_native

    def fail_cleanup(*args, **kwargs):
        run_native(*args, **kwargs)
        raise OSError("synthetic cleanup failure")

    monkeypatch.setattr(agent_module, "run_native", fail_cleanup)
    with pytest.raises(RuntimeError, match="no valid scored results"):
        execute(tmp_path, "liberopro", "success")
    artifacts = Artifacts(tmp_path / "results" / "synthetic-liberopro-success.jsonl")
    record = artifacts.records(latest=False)[0]
    assert record["score_status"] == "runtime_error"
    assert record["score"] is None
    assert "synthetic cleanup failure" in record["error"]["error"]
    assert read_native_files(artifacts, record)["success"] is True
    assert record["response_json"]["completed"] is False
