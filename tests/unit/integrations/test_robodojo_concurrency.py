"""Constructed contracts for concurrent RoboDojo episodes, infra-invalid
classification, labelled replacement attempts and the reporting gate.

No simulator, GPU or Apollo process runs here; real-GPU checks are separate.
"""

import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.integrations.apollo import robotics as adapter
from alphadiana.integrations.apollo import robotics_gate as gate
from alphadiana.integrations.apollo import robotics_worker as worker
from alphadiana.harness._native.process import run_native
from alphadiana.integrations.apollo.robotics_slots import (
    SlotPool,
    SlotsCancelled,
    owner_alive,
    parse_gpu_slots,
    slot_policy,
)
from alphadiana.results.attempts import AttemptAuthority, TrackedRedoError

SLOTS = {"gpus": [0, 1], "per_gpu": 2, "worker_port_base": 19200, "stagger_s": 180}


@pytest.fixture(autouse=True)
def _keep_signal_handlers():
    """Agents install SIGTERM/SIGINT handlers; never leak them across tests."""
    saved = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT)}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


# --- slots -------------------------------------------------------------------


def test_slots_fill_one_gpu_before_the_next_with_distinct_ports():
    slots, stagger = parse_gpu_slots(SLOTS)
    assert [(s.gpu, s.worker_port) for s in slots] == [
        (0, 19200),
        (0, 19201),
        (1, 19202),
        (1, 19203),
    ]
    assert stagger == 180.0
    assert (
        parse_gpu_slots({k: v for k, v in SLOTS.items() if k != "stagger_s"})[1]
        == 180.0
    )


@pytest.mark.parametrize(
    "change",
    [
        {"gpus": []},
        {"gpus": [0, 0]},
        {"gpus": [-1]},
        {"per_gpu": 0},
        {"worker_port_base": 65535},
        {"worker_port_base": 80},
        {"stagger_s": -1},
        {"unknown": 1},
    ],
)
def test_invalid_slot_settings_are_refused(change):
    with pytest.raises(ValueError):
        parse_gpu_slots({**SLOTS, **change})


def _pool(ledger, now, waits, config=SLOTS, **options):
    if "stagger_s" in options:
        config = {**config, "stagger_s": options.pop("stagger_s")}
    return SlotPool(
        *parse_gpu_slots(config),
        ledger_dir=ledger,
        probe=options.pop("probe", lambda slot: True),
        clock=lambda: now[0],
        sleep=options.pop("sleep", waits.append),
        **options,
    )


def test_starts_are_staggered_per_gpu_and_rate_limited_per_host(tmp_path):
    now, waits = [1000.0], []
    pool = _pool(tmp_path, now, waits, {**SLOTS, "per_gpu": 3})
    first, second, third = pool.acquire(), pool.acquire(), pool.acquire()
    assert [s.gpu for s in (first, second, third)] == [0, 0, 0]
    assert waits == [180.0, 360.0]  # the first start on a GPU never waits
    fourth = pool.acquire()
    # GPU 1 is idle, but at most two simulators may start within 240 s on a
    # host: starts at 1000/1180/1360 push it to 1420.
    assert fourth.gpu == 1 and waits[-1] == 420.0
    now[0] += 2000
    assert pool.release(second) is True
    assert pool.acquire() == second  # lowest free slot first, no wait after the gap
    assert waits[-1] == 420.0
    pool.release(fourth)
    with pytest.raises(ValueError, match="twice"):
        pool.release(fourth)


def test_two_runs_on_one_host_never_share_a_seat_or_a_port(tmp_path):
    """A method run and its VLA-only control share the host ledger."""
    now, waits = [0.0], []
    method = _pool(tmp_path, now, waits, stagger_s=0, host_starting_s=0)
    control = _pool(tmp_path, now, waits, stagger_s=0, host_starting_s=0)
    taken = [method.acquire(), control.acquire(), method.acquire(), control.acquire()]
    assert sorted((s.gpu, s.worker_port) for s in taken) == [
        (0, 19200),
        (0, 19201),
        (1, 19202),
        (1, 19203),
    ]

    class Full(Exception):
        pass

    def full(_):
        raise Full

    blocked = _pool(tmp_path, now, waits, sleep=full, stagger_s=0, host_starting_s=0)
    with pytest.raises(Full):  # every seat on the host is taken: it must wait
        blocked.acquire()
    method.release(taken[0])
    assert blocked.acquire() == taken[0]


def test_host_start_rate_is_shared_across_runs(tmp_path):
    now, waits = [0.0], []
    one = _pool(tmp_path, now, waits, {**SLOTS, "gpus": [0]})
    two = _pool(tmp_path, now, waits, {**SLOTS, "gpus": [1], "worker_port_base": 19300})
    three = _pool(
        tmp_path, now, waits, {**SLOTS, "gpus": [2], "worker_port_base": 19400}
    )
    one.acquire(), two.acquire(), three.acquire()
    assert waits == [240.0]  # the third start on the host waits for the window


def test_a_busy_slot_is_quarantined_until_clean(tmp_path):
    now, waits, busy = [0.0], [], [3]

    def probe(slot):
        busy[0] -= 1
        return busy[0] < 0

    pool = _pool(tmp_path, now, waits, probe=probe, poll_s=1.0)
    slot = pool.acquire()
    assert pool.release(slot) is True
    assert waits == [1.0, 1.0, 1.0]  # held until the port and payload cleared
    assert pool.free_count == len(pool)


def test_a_slot_that_never_clears_is_retired_and_reclaimed(tmp_path):
    now, waits, reclaimed = [0.0], [], []
    pool = _pool(
        tmp_path,
        now,
        waits,
        probe=lambda slot: False,
        reclaim=reclaimed.append,
        poll_s=10.0,
        quarantine_s=60.0,
    )
    slot = pool.acquire()
    assert pool.release(slot) is False
    assert reclaimed == [slot]  # its leftover rd-sim payload was killed once
    assert slot.index in pool.retired
    other = _pool(tmp_path, now, waits)
    assert other.acquire() != slot  # its locks stay held host-wide


# --- concurrent episodes keep their inputs ------------------------------------


@pytest.fixture
def fast_slots(tmp_path, monkeypatch):
    """Slots on a private ledger, with no real start waits or port probes."""

    def pool(*args, **kwargs):
        kwargs.update(probe=lambda slot: True, poll_s=0.001, host_starting_s=0)
        return SlotPool(*args, **kwargs)

    monkeypatch.setattr(adapter, "SlotPool", pool)
    return {**SLOTS, "stagger_s": 0, "ledger_dir": str(tmp_path / "ledger")}


@pytest.fixture
def episodes(tmp_path, monkeypatch):
    """Ten constructed episodes whose execution and evidence are stubbed."""
    config = tmp_path / "recipe.yaml"
    config.write_text("# constructed recipe\n")
    tasks = [
        SimpleNamespace(
            task_id=f"case-{i}",
            attachments=None,
            metadata={
                "execution_id": f"{i + 1:032x}",
                "_lifecycle_path": str(tmp_path / f"run{i}/lifecycle/t.jsonl"),
                "robotics": {"case": i},
            },
        )
        for i in range(10)
    ]
    monkeypatch.setattr(
        adapter,
        "expected_episode",
        lambda task: {"case": task.metadata["robotics"]["case"]},
    )
    projection = SimpleNamespace(
        correct=False, terminal_reason="native_terminal", episode_id="e"
    )
    readback = SimpleNamespace(
        projection=projection, record=SimpleNamespace(metrics_evidence_status="partial")
    )
    monkeypatch.setattr(adapter, "verified_episode", lambda *a, **k: (readback, "d"))
    settings = {
        "python_executable": __import__("sys").executable,
        "config_paths": {t.task_id: str(config) for t in tasks},
    }
    return tasks, settings


def _requests(tasks, settings, monkeypatch, *, concurrent, slots=None):
    seen, active, lock = {}, set(), threading.Lock()

    def run(argv, **kwargs):
        request = json.loads(Path(argv[-1]).read_text())
        slot = request.get("slot")
        if slot is not None:
            key = (slot["gpu"], slot["worker_port"])
            with lock:
                assert key not in active, "two live episodes shared one slot"
                assert kwargs["env"]["ROBODOJO_GPU"] == str(slot["gpu"])
                active.add(key)
            time.sleep(0.01)
            with lock:
                active.discard(key)
        seen[request["expected"]["case"]] = request

    monkeypatch.setattr(adapter, "run_native", run)
    mode = "parallel" if concurrent else "serial"
    tasks = [
        SimpleNamespace(
            task_id=t.task_id,
            attachments=None,
            metadata={
                **t.metadata,
                "_lifecycle_path": t.metadata["_lifecycle_path"].replace(
                    "/run", f"/{mode}"
                ),
            },
        )
        for t in tasks
    ]
    agent = adapter.ApolloRoboticsAgent()
    if concurrent:
        settings = {**settings, "gpu_slots": slots}
    agent.setup(settings)
    if concurrent:
        threads = [threading.Thread(target=agent.solve, args=(t,)) for t in tasks]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert agent.slots.free_count == len(agent.slots)  # every slot came back
    else:
        for task in tasks:
            agent.solve(task)
    return seen


def test_concurrency_never_changes_per_episode_inputs(
    episodes, monkeypatch, fast_slots
):
    tasks, settings = episodes
    serial = _requests(tasks, settings, monkeypatch, concurrent=False)
    parallel = _requests(
        tasks, settings, monkeypatch, concurrent=True, slots=fast_slots
    )
    placement = {"slot", "concurrent", "output_root"}
    assert len(serial) == len(parallel) == 10
    for case, request in serial.items():
        assert "slot" not in request
        assert {k: v for k, v in parallel[case].items() if k not in placement} == {
            k: v for k, v in request.items() if k != "output_root"
        }
        assert parallel[case]["concurrent"] is True


def test_a_slot_moves_only_the_worker_port():
    assert worker.slot_overrides(None) == []
    assert worker.slot_overrides({"index": 3, "gpu": 1, "worker_port": 19203}) == [
        "environment.options.backend.options.port=19203"
    ]


LAUNCHER = ("/opt/rdh/rdsim_launch.py", "-m", "alphaapollo.worker")


def _apollo_config(port, lifecycle, command=LAUNCHER):
    backend = {"type": "robodojo", "options": {"port": port, "worker_command": command}}
    options = {} if lifecycle is None else {"lifecycle": lifecycle}
    return SimpleNamespace(
        environment=SimpleNamespace(options={"backend": backend}),
        deployment=SimpleNamespace(options=options),
    )


def test_concurrent_slots_require_the_shared_external_vla():
    slot = {"index": 0, "gpu": 0, "worker_port": 19200}
    worker._check_slot(_apollo_config(19200, "external"), slot, True)
    worker._check_slot(_apollo_config(19200, None), slot, False)
    for lifecycle in (None, "managed"):
        with pytest.raises(ValueError, match="shared external VLA"):
            worker._check_slot(_apollo_config(19200, lifecycle), slot, True)
    with pytest.raises(ValueError, match="worker port"):
        worker._check_slot(_apollo_config(19113, "external"), slot, True)


def _recipe_without_deployment(driver, policy):
    """A recipe as Apollo parses it, with no deployment resource."""
    config = _apollo_config(19200, None)
    config.environment.options["backend"]["options"].update(
        enable_depth=False, enable_calibration=True
    )
    config.evaluation_profile = SimpleNamespace(
        benchmark="robodojo", episode_timeout_s=6000
    )
    config.deployment = None
    config.driver = SimpleNamespace(type=driver)
    config.policy = None if policy is None else SimpleNamespace(type=policy)
    config.execution = SimpleNamespace(concurrency=1, resume=False)
    config.runtimes = {}
    return config


@pytest.mark.parametrize(
    ("driver", "policy", "admitted"),
    [
        ("agent", None, True),
        ("agent", "robodojo_openpi", False),
        ("direct", "robodojo_openpi", False),
    ],
)
def test_without_a_deployment_only_an_agent_with_no_vla_runs_concurrently(
    driver, policy, admitted, monkeypatch, tmp_path
):
    """The slot check and the reportable gate apply Apollo's own definition."""
    config_module = pytest.importorskip("alphaapollo.workflows.config")
    robotics_module = pytest.importorskip("alphaapollo.workflows.robotics")
    config = _recipe_without_deployment(driver, policy)
    monkeypatch.setattr(config_module, "compose_config_mapping", lambda path: {})
    monkeypatch.setattr(
        robotics_module, "parse_robotics_run_config", lambda *a, **k: config
    )
    path = tmp_path / "recipe.yaml"
    path.write_text("")
    summary = worker.recipe_summary(str(path))
    slot = {"index": 0, "gpu": 0, "worker_port": 19200}
    worker._check_slot(config, slot, False)
    gate.check_recipe_summary(summary, driver=driver, concurrent=False)
    if admitted:
        worker._check_slot(config, slot, True)
        gate.check_recipe_summary(summary, driver=driver, concurrent=True)
        return
    with pytest.raises(ValueError, match="shared external VLA"):
        worker._check_slot(config, slot, True)
    with pytest.raises(ValueError, match="shared external VLA"):
        gate.check_recipe_summary(summary, driver=driver, concurrent=True)


@pytest.mark.parametrize(
    "command",
    [("/opt/rdh/worker-wrapper.sh",), ("python", "-m", "alphaapollo.worker"), None],
)
def test_slots_refuse_a_worker_that_bypasses_the_rdsim_launcher(command):
    """Only rdsim_launch.py reads ROBODOJO_GPU; without it sims share one GPU."""
    pytest.importorskip("alphaapollo")
    slot = {"index": 0, "gpu": 1, "worker_port": 19200}
    with pytest.raises(ValueError, match="rdsim_launch.py"):
        worker._check_slot(_apollo_config(19200, "external", command), slot, False)
    module_form = ("python", "-m", "alphaapollo.x.rdsim_launch", "-m", "w")
    worker._check_slot(_apollo_config(19200, "external", module_form), slot, False)


def test_worker_gets_time_to_tear_down_rdsim(episodes, monkeypatch):
    tasks, settings = episodes
    seen = []
    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: seen.append(k))
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    agent.solve(tasks[0])
    assert seen[0]["terminate_grace_s"] >= 25


@pytest.mark.parametrize("grace,finished", [(5.0, True), (0.2, False)])
def test_run_native_waits_the_grace_after_sigterm(tmp_path, grace, finished):
    marker = tmp_path / "torn-down"
    script = (
        "import signal, sys, time\n"
        "def stop(*_):\n"
        "    time.sleep(1)\n"
        f"    open({str(marker)!r}, 'w').close()\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        "time.sleep(60)\n"
    )
    with pytest.raises(subprocess.TimeoutExpired):
        run_native(
            [sys.executable, "-c", script],
            cwd=tmp_path,
            env={"PATH": "/usr/bin:/bin"},
            log=tmp_path / "log",
            timeout=1.0,
            terminate_grace_s=grace,
        )
    assert marker.exists() is finished


def _experiment(**changes):
    values = dict(
        benchmark_name="robodojo",
        benchmark_config={},
        scorer_name="apollo_robotics_episode",
        strict_isolation=False,
        num_samples=1,
        max_concurrent=1,
        task_retries=0,
        redo_all=True,
        agent_config={
            "python_executable": __import__("sys").executable,
            "config_paths": {"t": __file__},
        },
    )
    values.update(changes)
    return SimpleNamespace(**values)


def test_concurrency_needs_slots_and_stays_within_them():
    validate = adapter.ApolloRoboticsAgent.validate_experiment_config
    assert validate(_experiment()) == []
    assert any("gpu_slots" in e for e in validate(_experiment(max_concurrent=4)))
    with_slots = {**_experiment().agent_config, "gpu_slots": SLOTS}
    assert validate(_experiment(max_concurrent=4, agent_config=with_slots)) == []
    assert any(
        "between 1 and the 4" in e
        for e in validate(_experiment(max_concurrent=5, agent_config=with_slots))
    )
    assert any(
        "RoboDojo" in e
        for e in validate(
            _experiment(
                benchmark_name="liberopro", max_concurrent=2, agent_config=with_slots
            )
        )
    )


# --- fault injection: infra-invalid, never a measured failure -----------------


@pytest.mark.parametrize(
    "fault,reason,error_type",
    [
        ("crash", "worker_failed", "agent_error"),
        ("kill", "diana_timeout", "timeout"),
        ("evidence", "evidence_invalid", "agent_error"),
    ],
)
def test_faults_are_infra_invalid_and_release_their_slot(
    episodes, monkeypatch, fast_slots, fault, reason, error_type
):
    tasks, settings = episodes

    def run(argv, **kwargs):
        if fault == "crash":
            raise RuntimeError("Native harness exited -9; diagnostics: log")
        if fault == "kill":
            raise subprocess.TimeoutExpired("worker", 7800)

    def invalid(*args, **kwargs):
        raise ValueError("Apollo episode did not produce a valid native outcome")

    monkeypatch.setattr(adapter, "run_native", run)
    if fault == "evidence":
        monkeypatch.setattr(adapter, "verified_episode", invalid)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup({**settings, "gpu_slots": fast_slots})
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as error:
        agent.solve(tasks[0])
    response = error.value.partial_response
    assert error.value.error_type == error_type
    assert response.answer is None
    assert response.metadata["robotics_outcome"] == "infra_invalid"
    assert response.metadata["infra_reason"] == reason
    assert agent.slots.free_count == len(agent.slots)
    rescored = adapter.ApolloRoboticsScorer().rescore(
        tasks[0], response, artifacts=None
    )
    assert (rescored.correct, rescored.score) == (None, None)
    assert rescored.metadata == {"infra_invalid": True, "infra_reason": reason}


@pytest.mark.parametrize("valid", [True, False])
def test_a_killed_episode_records_whether_valid_evidence_existed(
    episodes, monkeypatch, valid
):
    tasks, settings = episodes

    def kill(*args, **kwargs):
        raise subprocess.TimeoutExpired("worker", 7800)

    def readback(*args, **kwargs):
        if not valid:
            raise ValueError("Missing Apollo native episode plan")
        projection = SimpleNamespace(correct=False)
        return SimpleNamespace(projection=projection), "d"

    monkeypatch.setattr(adapter, "run_native", kill)
    monkeypatch.setattr(adapter, "verified_episode", readback)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as error:
        agent.solve(tasks[0])
    metadata = error.value.partial_response.metadata
    assert metadata["robotics_outcome"] == "infra_invalid"  # still unscored
    assert metadata["evidence_at_kill"]["valid"] is valid
    if valid:
        assert metadata["evidence_at_kill"]["native_success"] is False


def test_default_deadline_is_a_backstop_above_the_episode_clock(episodes):
    _, settings = episodes
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    assert agent.config["timeout"] == 7800 > gate.AGENT_EPISODE_CLOCK_S
    direct = adapter.ApolloDirectVLAAgent()
    direct.setup(settings)
    assert direct.config["timeout"] == 3600


# --- replacement attempts -----------------------------------------------------


def _record(task_id, attempt=None):
    metadata = {} if attempt is None else {"robotics_attempt": attempt}
    return {"task_id": task_id, "sample_index": 0, "metadata": metadata}


def test_replacements_are_labelled_and_never_counted_as_primary():
    replacement = {"role": "replacement", "replaces_run_id": "f434m", "reason": "infra"}
    split = adapter.robotics_attempts(
        [_record("a"), {**_record("b"), "run_id": "f434m"}, _record("b", replacement)]
    )
    assert [r["task_id"] for r in split["primary"]] == ["a", "b"]
    assert [r["task_id"] for r in split["replacements"]] == ["b"]
    for primary, reason in [
        (_record("b"), "legacy"),
        ({**_record("b"), "run_id": "elsewhere"}, "different primary"),
    ]:
        with pytest.raises(ValueError, match=reason):
            adapter.robotics_summary([primary, _record("b", replacement)])
    with pytest.raises(ValueError, match="Two primary"):
        adapter.robotics_attempts([_record("a"), _record("a")])
    with pytest.raises(ValueError, match="no primary"):
        adapter.robotics_attempts([_record("c", replacement)])
    with pytest.raises(ValueError, match="name the run"):
        adapter.robotics_attempts([_record("a"), _record("a", {"role": "replacement"})])


@pytest.mark.parametrize(
    "attempt",
    [
        {"role": "retry"},
        {"role": "replacement"},
        {"role": "replacement", "replaces_run_id": "", "reason": "x"},
        {"role": "primary", "reason": "x"},
    ],
)
def test_invalid_attempt_labels_are_refused(episodes, attempt):
    _, settings = episodes
    with pytest.raises(ValueError):
        adapter.validate_config({**settings, "attempt": attempt})


def test_replacement_label_reaches_every_record(episodes, monkeypatch):
    tasks, settings = episodes
    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: None)
    label = {"role": "replacement", "replaces_run_id": "run-1", "reason": "infra"}
    agent = adapter.ApolloRoboticsAgent()
    agent.setup({**settings, "attempt": label})
    assert agent.solve(tasks[0]).metadata["robotics_attempt"] == label


def test_an_in_place_redo_cannot_overwrite_a_recorded_attempt(tmp_path):
    authority = AttemptAuthority(tmp_path, "fast10-a")
    attempt = authority.admit("case-0", 0)
    row = {
        "run_id": "fast10-a",
        "attempt_id": attempt.attempt_id,
        "task_id": "case-0",
        "sample_index": 0,
        "score_status": "valid_scored",
        "timestamp": "2026-11-21T00:00:00Z",
        "predicted": False,
        "score": 0.0,
        "correct": False,
    }
    authority.results.write_text(json.dumps(row) + "\n")
    # apollo_robotics forces redo_all=True, so rerunning the same run_id is
    # refused; a replacement must be a new, labelled run.
    with pytest.raises(TrackedRedoError):
        AttemptAuthority(tmp_path, "fast10-a").check_recovery(redo_all=True)


# --- reporting gate -----------------------------------------------------------


def _write(path, value):
    path.write_text(json.dumps(value))
    return path


@pytest.fixture
def gate_inputs(tmp_path, monkeypatch):
    host = {"kernel": "6.8.0", "cpu_model": "Xeon", "cpu_count": 64, "mem_gib": 503.5}
    run_dir = tmp_path / "verify-run"
    run_dir.mkdir()
    _write(run_dir / "fingerprint.json", {"host": {"label": "rd-setup-rtx", **host}})
    setup = _write(
        tmp_path / "setup-result.json",
        {
            "verdict": "usable",
            "release": "rc1.4.5",
            "render_class": "rtx",
            "gpus": "0",
            "gpu_model": "NVIDIA GeForce RTX 3090",
            "driver": "570.207",
            "selftest": {"image_sha256": "a" * 64},
            "run_dir": str(run_dir),
        },
    )
    launch = _write(
        tmp_path / "launch.json",
        {
            "rd_sim": "/r/rd-sim",
            "robodojo_revision": "fbfbbcb",
            "image_sha256": "a" * 64,
            "gpu": 0,
        },
    )
    monkeypatch.setenv("RDSIM_LAUNCH_CONFIG", str(launch))
    monkeypatch.delenv("ROBODOJO_GPU", raising=False)
    monkeypatch.setattr(gate, "host_fingerprint", lambda: dict(host))
    rtx = {"name": "NVIDIA GeForce RTX 3090", "driver": "570.207"}
    monkeypatch.setattr(gate, "query_gpus", lambda: {0: dict(rtx), 1: dict(rtx)})
    summary = {
        "sha256": "b" * 64,
        "composed_sha256": "c" * 64,
        "benchmark": "robodojo",
        "backend": "robodojo",
        "rdsim_launcher": True,
        "driver": "agent",
        "execution_concurrency": 1,
        "resume": False,
        "episode_timeout_s": 6000,
        "policy_lifecycle": "external",
        "observation": {"enable_depth": False, "enable_calibration": True},
        "runtimes": {"planner": {"type": "openai", "model": "qwen3.8-27b-fp8"}},
    }
    clean = {"path": "/src/alphaapollo", "commit": "1" * 40, "dirty": False}
    checked = {
        "recipes": {"/r.yaml": summary},
        "code": {"alphaapollo": clean, "alphacore": clean, "alphadiana": clean},
    }
    monkeypatch.setattr(
        gate, "recipe_check", lambda *a: json.loads(json.dumps(checked))
    )
    monkeypatch.setattr(
        worker,
        "code_identity",
        lambda names=(): {"alphadiana": {**clean, "path": "/d"}},
    )
    config = {
        "python_executable": "/py",
        "config_paths": {"t": "/r.yaml"},
        "timeout": 7800,
        "rd_setup_result": str(setup),
    }
    return config, setup, launch, checked


def test_gate_accepts_a_verified_run_and_records_provenance(gate_inputs):
    config, *_ = gate_inputs
    provenance = gate.reportable_provenance(config, driver="agent", concurrent=True)
    assert provenance["rd_setup"]["verdict"] == "usable"
    assert provenance["host_class"] == "rtx"
    assert provenance["rdsim_launch"]["image_sha256"] == "a" * 64
    # The episode interpreter's alphadiana and the runner's are both recorded.
    assert set(provenance["code"]) == {
        "alphaapollo",
        "alphacore",
        "alphadiana",
        "alphadiana_runner",
    }
    recipe = provenance["recipes"]["/r.yaml"]
    assert recipe["runtimes"]["planner"]["model"] == "qwen3.8-27b-fp8"
    assert recipe["observation_mode"] == "rgb+calibration"


def test_gate_accepts_concurrent_episodes_of_an_agent_without_a_vla(
    gate_inputs, monkeypatch
):
    config, _, _, checked = gate_inputs
    checked["recipes"]["/r.yaml"].update(policy_lifecycle=None, vla_free=True)
    monkeypatch.setattr(gate, "recipe_check", lambda *a: checked)
    provenance = gate.reportable_provenance(config, driver="agent", concurrent=True)
    assert provenance["recipes"]["/r.yaml"]["policy_lifecycle"] is None


def _mutate(gate_inputs, monkeypatch, case):
    config, setup, launch, checked = gate_inputs
    summary = checked["recipes"]["/r.yaml"]
    if case == "not-usable":
        _write(setup, {"verdict": "needs-l2"})
    elif case == "no-rdsim":
        monkeypatch.delenv("RDSIM_LAUNCH_CONFIG")
    elif case == "num-envs":
        _write(launch, {**json.loads(launch.read_text()), "num_envs": 10})
    elif case == "clock":
        summary["episode_timeout_s"] = 3600
    elif case == "managed-vla":
        summary["policy_lifecycle"] = "managed"
    elif case == "serial-recipe":
        summary["execution_concurrency"] = 2
    elif case == "dirty":
        checked["code"]["alphaapollo"]["dirty"] = True
    elif case == "deadline":
        config["timeout"] = 6000
    elif case == "small-margin":
        config["timeout"] = 6001
    elif case == "just-below":
        config["timeout"] = 7799
    elif case == "no-launcher":
        summary["rdsim_launcher"] = False
    elif case == "other-image":
        result = json.loads(setup.read_text())
        _write(setup, {**result, "selftest": {"image_sha256": "e" * 64}})
    elif case == "other-host":
        monkeypatch.setattr(
            gate, "host_fingerprint", lambda: {"kernel": "5.4", "cpu_model": "Xeon"}
        )
    elif case == "other-gpu-model":
        a100 = {"name": "NVIDIA A100-SXM4-80GB", "driver": "570.207"}
        monkeypatch.setattr(gate, "query_gpus", lambda: {0: a100})
    elif case == "other-driver":
        rtx595 = {"name": "NVIDIA GeForce RTX 3090", "driver": "595.99"}
        monkeypatch.setattr(gate, "query_gpus", lambda: {0: rtx595})
    elif case == "missing-gpu":
        config["gpu_slots"] = {"gpus": [0, 7], "per_gpu": 1, "worker_port_base": 19200}
    elif case == "observation-undeclared":
        summary["observation"] = {"enable_depth": None, "enable_calibration": True}
    elif case == "dirty-episode-diana":
        checked["code"]["alphadiana"] = {**checked["code"]["alphadiana"], "dirty": True}
    elif case == "dirty-runner-diana":
        dirty = {"path": "/d", "commit": "1" * 40, "dirty": True}
        monkeypatch.setattr(
            worker, "code_identity", lambda names=(): {"alphadiana": dirty}
        )
    monkeypatch.setattr(gate, "recipe_check", lambda *a: checked)
    return config


@pytest.mark.parametrize(
    "case",
    [
        "not-usable",
        "no-rdsim",
        "num-envs",
        "clock",
        "managed-vla",
        "serial-recipe",
        "dirty",
        "deadline",
        "small-margin",
        "just-below",
        "no-launcher",
        "other-image",
        "other-host",
        "other-gpu-model",
        "other-driver",
        "missing-gpu",
        "observation-undeclared",
        "dirty-episode-diana",
        "dirty-runner-diana",
    ],
)
def test_gate_refuses_unproven_conditions(gate_inputs, monkeypatch, case):
    config = _mutate(gate_inputs, monkeypatch, case)
    with pytest.raises(ValueError):
        gate.reportable_provenance(config, driver="agent", concurrent=True)


def test_reportable_setup_refuses_before_any_episode(
    episodes, gate_inputs, monkeypatch
):
    tasks, settings = episodes
    config, setup, *_ = gate_inputs
    _write(setup, {"verdict": "not-usable"})
    ran = []
    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: ran.append(a))
    agent = adapter.ApolloRoboticsAgent()
    with pytest.raises(ValueError, match="not 'usable'"):
        agent.setup({**settings, "reportable": True, "rd_setup_result": str(setup)})
    assert ran == []


def test_reportable_provenance_is_attached_to_every_record(
    episodes, gate_inputs, monkeypatch, fast_slots
):
    tasks, settings = episodes
    _, setup, _, checked = gate_inputs
    _bind_recipes(monkeypatch, checked, settings)
    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: None)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(
        {
            **settings,
            "reportable": True,
            "rd_setup_result": str(setup),
            "gpu_slots": fast_slots,
        }
    )
    response = agent.solve(tasks[0])
    assert response.metadata["robotics_provenance"]["rd_setup"]["verdict"] == "usable"
    assert response.metadata["robotics_slot"] == {
        "index": 0,
        "gpu": 0,
        "worker_port": 19200,
    }
    assert response.metadata["robotics_outcome"] == "valid"


def _bind_recipes(monkeypatch, checked, settings):
    """Let the gate see the episodes' real recipe path and digest."""
    path = next(iter(settings["config_paths"].values()))
    summary = {
        **checked["recipes"]["/r.yaml"],
        "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
    }
    bound = {**checked, "recipes": {path: summary}}
    monkeypatch.setattr(gate, "recipe_check", lambda *a: json.loads(json.dumps(bound)))
    return path


def test_a_recipe_edited_after_the_gate_stops_the_run(
    episodes, gate_inputs, monkeypatch, fast_slots
):
    tasks, settings = episodes
    _, setup, _, checked = gate_inputs
    path = _bind_recipes(monkeypatch, checked, settings)
    ran = []
    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: ran.append(a))
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(
        {
            **settings,
            "reportable": True,
            "rd_setup_result": str(setup),
            "gpu_slots": fast_slots,
        }
    )
    Path(path).write_text("# edited after the gate\n")
    with pytest.raises(adapter.ApolloRoboticsProtocolError, match="changed after"):
        agent.solve(tasks[0])
    with pytest.raises(adapter.ApolloRoboticsProtocolError, match="halted"):
        agent.solve(tasks[1])
    assert ran == []


# --- protocol errors, exclusions and summaries --------------------------------


def test_a_refused_episode_still_carries_its_labels(episodes):
    tasks, settings = episodes
    label = {"role": "replacement", "replaces_run_id": "run-1", "reason": "infra"}
    agent = adapter.ApolloRoboticsAgent()
    agent.setup({**settings, "attempt": label})
    stray = SimpleNamespace(
        task_id="unknown", attachments=None, metadata=tasks[0].metadata
    )
    with pytest.raises(adapter.ApolloRoboticsProtocolError) as error:
        agent.solve(stray)
    metadata = error.value.partial_response.metadata
    assert metadata["robotics_attempt"] == label
    assert metadata["robotics_outcome"] == "protocol_error"
    assert error.value.error_type == "protocol_error"
    split = adapter.robotics_attempts(
        [
            {
                "task_id": "unknown",
                "run_id": "run-1",
                "metadata": {"robotics_attempt": {"role": "primary"}},
            },
            {"task_id": "unknown", "metadata": metadata},
        ]
    )
    assert len(split["replacements"]) == 1  # never a second primary


def test_a_wrong_case_stops_the_run_instead_of_counting_infra(episodes, monkeypatch):
    tasks, settings = episodes
    calls = []

    def mismatch(*args, **kwargs):
        calls.append(1)
        raise adapter.EpisodeIdentityError("Apollo episode reset_seed differs")

    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: None)
    monkeypatch.setattr(adapter, "verified_episode", mismatch)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    with pytest.raises(adapter.ApolloRoboticsProtocolError) as error:
        agent.solve(tasks[0])
    assert error.value.partial_response.metadata["robotics_outcome"] == "protocol_error"
    with pytest.raises(adapter.ApolloRoboticsProtocolError, match="halted"):
        agent.solve(tasks[1])
    assert calls == [1]  # the next episode never started


def test_a_worker_refusal_is_a_protocol_error(episodes, monkeypatch):
    tasks, settings = episodes

    def refuse(argv, **kwargs):
        request = json.loads(Path(argv[-1]).read_text())
        refused = Path(request["output_root"]).parent / "protocol_error.json"
        refused.write_text(json.dumps({"error": "case differs"}))
        raise RuntimeError("Native harness exited 1")

    monkeypatch.setattr(adapter, "run_native", refuse)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    with pytest.raises(adapter.ApolloRoboticsProtocolError):
        agent.solve(tasks[0])
    assert agent.halted


def test_identity_checks_raise_identity_errors(monkeypatch):
    """verified_episode marks a different case as a protocol (identity) error."""
    import alphaapollo.workflows.robotics as api

    manifest = {
        "method": {"driver": "agent", "memory": None},
        "backend": {"type": "robodojo"},
        "evaluator": {"identity": "e"},
    }
    plan = {"entries": [{"episode": {"case": 9}}], "run_manifest_digest": "d"}
    monkeypatch.setattr(
        api, "read_robotics_episode_plan", lambda root: (manifest, plan)
    )
    monkeypatch.setattr(
        adapter, "expected_episode", lambda task: {"benchmark": "robodojo"}
    )

    def differs(expected, episode, driver="agent"):
        raise ValueError("Apollo episode case differs from the Diana task")

    monkeypatch.setattr(adapter, "check_episode", differs)
    with pytest.raises(adapter.EpisodeIdentityError):
        adapter.verified_episode(SimpleNamespace(), Path("/x"))


def _exclusion_readback():
    native = {
        "status": "native_unstable_excluded",
        "native_unstable": True,
        "complete": True,
        "valid_for_success_rate": False,
        "metric_authority": "vla-evaluation-harness",
        "native_success": False,
        "score": 0.2,
    }
    projection = SimpleNamespace(
        validity="EVIDENCE_INVALID",
        terminal_reason="native_unstable_excluded",
        correct=None,
        episode_id="ep",
        error="excluded from success rate",
    )
    evidence = {"execution": {"boundaries": {"robodojo": {"native_outcome": native}}}}
    return SimpleNamespace(projection=projection, evidence=evidence), native


def test_an_official_exclusion_keeps_its_own_status(episodes, monkeypatch):
    tasks, settings = episodes
    readback, native = _exclusion_readback()

    def excluded(*args, **kwargs):
        raise adapter.OfficialExclusionEvidence(readback, "d", native)

    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: None)
    monkeypatch.setattr(adapter, "verified_episode", excluded)
    agent = adapter.ApolloDirectVLAAgent()
    agent.setup(settings)
    response = agent.solve(tasks[0])  # returned, not raised: not infra-invalid
    assert response.answer is None
    assert response.finish_reason == "native_unstable_excluded"
    assert response.metadata["robotics_outcome"] == "official_exclusion"
    score = adapter.ApolloDirectVLAScorer()._score(tasks[0], response, Path("/x"))
    assert (score.correct, score.score) == (None, None)
    assert score.metadata["native_official_exclusion"] is True
    assert score.metadata["native_score"] == 0.2
    assert agent.halted is None


def test_exclusion_detection_requires_the_complete_native_record():
    readback, native = _exclusion_readback()
    assert adapter._official_exclusion(readback) == native
    for key, value in [
        ("native_unstable", False),
        ("complete", False),
        ("valid_for_success_rate", True),
        ("metric_authority", "planner"),
    ]:
        broken, _ = _exclusion_readback()
        broken.evidence["execution"]["boundaries"]["robodojo"]["native_outcome"][
            key
        ] = value
        assert adapter._official_exclusion(broken) is None


def test_a_claimed_exclusion_with_valid_evidence_is_refused(monkeypatch):
    projection = SimpleNamespace(correct=True, episode_id="ep")
    monkeypatch.setattr(
        adapter,
        "verified_episode",
        lambda *a, **k: (SimpleNamespace(projection=projection), "d"),
    )
    response = SimpleNamespace(
        answer=None,
        finish_reason="native_unstable_excluded",
        response_json={"run_manifest_digest": "d", "episode_id": "ep"},
    )
    with pytest.raises(ValueError, match="VALID"):
        adapter.ApolloRoboticsScorer()._score(SimpleNamespace(), response, Path("/x"))


def _scored(task_id, outcome, correct=None, attempt=None):
    metadata = {"robotics_outcome": outcome}
    if attempt:
        metadata["robotics_attempt"] = attempt
    return {"task_id": task_id, "correct": correct, "metadata": metadata}


def test_summary_keeps_unscored_episodes_out_of_the_denominator():
    replacement = {"role": "replacement", "replaces_run_id": "run-1", "reason": "infra"}
    summary = adapter.robotics_summary(
        [
            _scored("a", "valid", True),
            _scored("b", "valid", False),
            {**_scored("c", "infra_invalid"), "run_id": "run-1"},
            _scored("d", "protocol_error"),
            _scored("e", "official_exclusion"),
            _scored("c", "valid", True, replacement),
        ]
    )
    primary = summary["primary"]
    assert (primary["valid"], primary["successes"], primary["success_rate"]) == (
        2,
        1,
        0.5,
    )
    assert (
        primary["infra_invalid"],
        primary["protocol_error"],
        primary["official_exclusion"],
    ) == (1, 1, 1)
    assert summary["replacements"]["successes"] == 1  # beside, never inside


_METRICS = {
    "env_steps": 300,
    "env_step_limit": 1050,
    "tool_calls": 4,
    "tool_calls_by_tool": {"vla_act": 3, "finish": 1},
    "tool_calls_by_disposition": {"ok": 3, "rejected": 1, "error": 0},
    "invalid_call_rate": 0.25,
    "stop_reason": "driver_stop:completed",
    "wall_time_s": 120.0,
}


def _score_with(monkeypatch, native):
    projection = SimpleNamespace(
        validity="VALID", correct=False, episode_id="ep", policy_steps=300
    )
    robodojo = {"native_outcome": native, "process_metrics": _METRICS}
    evidence = {"execution": {"boundaries": {"robodojo": robodojo}}}
    readback = SimpleNamespace(projection=projection, evidence=evidence)
    monkeypatch.setattr(adapter, "verified_episode", lambda *a, **k: (readback, "d"))
    response = SimpleNamespace(
        answer=False,
        finish_reason="",
        response_json={"run_manifest_digest": "d", "episode_id": "ep"},
    )
    return adapter.ApolloRoboticsScorer._score(SimpleNamespace(), response, Path("/x"))


def test_score_is_the_official_graded_score_with_process_metrics(monkeypatch):
    native = {
        "native_success": False,
        "score": 0.0,
        "native_score": 0.4,
        "native_score_raw": 40.0,
        "score_tiers_completed": 2,
        "score_tiers": [15.0, 40.0, 100.0],
        "native_score_error": None,
    }
    result = _score_with(monkeypatch, native)
    assert result.correct is False and result.score == 0.4
    assert result.metadata["score_source"] == "native_graded"
    assert result.metadata["native_score_raw"] == 40.0
    assert result.metadata["score_tiers_completed"] == 2
    assert result.metadata["process_metrics"] == _METRICS


@pytest.mark.parametrize(
    "native",
    [
        {"native_success": False, "score": 0.0},  # recorded before graded scores
        {"native_score": None, "native_score_error": "RuntimeError: unavailable"},
        {"native_score": 10**400},
    ],
)
def test_score_falls_back_to_success_only_without_a_graded_score(monkeypatch, native):
    result = _score_with(monkeypatch, native)
    assert result.score == 0.0 and result.metadata["native_score"] is None
    assert result.metadata["score_source"] == "success_fallback"


def test_summary_reports_graded_score_and_process_means_per_task():
    def record(task, case, correct, score=None, metrics=_METRICS):
        row = _scored(case, "valid", correct)
        row["task_metadata"] = {"robotics": {"case": {"task": task}}}
        row["score"] = float(correct) if score is None else score
        row["score_metadata"] = {
            "score_source": "success_fallback" if score is None else "native_graded",
            "process_metrics": metrics,
        }
        return row

    fewer = {**_METRICS, "tool_calls_by_tool": {"vla_act": 1}, "wall_time_s": 60.0}
    summary = adapter.robotics_summary(
        [
            record("build_tower", "a", False, 0.3),
            record("build_tower", "b", True, 1.0, fewer),
            record("cover_blocks", "c", False),  # graded score missing
            _scored("d", "infra_invalid"),
        ]
    )
    primary = summary["primary"]
    assert primary["success_rate"] == 1 / 3
    assert primary["mean_graded_score"] == pytest.approx(0.65)
    assert (primary["graded_scored"], primary["graded_missing"]) == (2, 1)
    process = primary["process_metrics"]
    assert process["episodes"] == 3
    assert process["means"]["wall_time_s"] == pytest.approx(100.0)
    assert process["means"]["tool_calls_by_tool.finish"] == pytest.approx(2 / 3)
    assert process["stop_reasons"] == {"driver_stop:completed": 3}
    tower = summary["per_task"]["build_tower"]
    assert tower["success_rate"] == 0.5
    assert tower["mean_graded_score"] == pytest.approx(0.65)
    assert summary["per_task"]["cover_blocks"]["graded_missing"] == 1
    assert summary["per_task"]["d"]["infra_invalid"] == 1


def test_summary_tool_means_require_the_corresponding_count_map():
    records = []
    for task_id, metrics in (
        ("a", {"tool_calls_by_tool": {"vla_act": 2}, "env_steps": 10}),
        ("b", {"tool_calls_by_tool": {}, "env_steps": 0}),
        ("c", {"env_steps": 20}),
    ):
        records.append(
            {
                **_scored(task_id, "valid", False),
                "score_metadata": {"process_metrics": metrics},
            }
        )
    process = adapter.robotics_summary(records)["primary"]["process_metrics"]
    assert process["episodes"] == 3
    assert process["means"] == {"env_steps": 10.0, "tool_calls_by_tool.vla_act": 1.0}


@pytest.mark.parametrize("run_id", ["../x", "a b", "/abs"])
def test_replacement_run_ids_are_validated(episodes, run_id):
    _, settings = episodes
    attempt = {"role": "replacement", "replaces_run_id": run_id, "reason": "infra"}
    with pytest.raises(ValueError, match="run ID"):
        adapter.validate_config({**settings, "attempt": attempt})


def test_a_replacement_cannot_reuse_its_own_run_id():
    attempt = {"role": "replacement", "replaces_run_id": "fast10-a", "reason": "x"}
    config = _experiment(
        run_id="fast10-a",
        agent_config={**_experiment().agent_config, "attempt": attempt},
    )
    errors = adapter.ApolloRoboticsAgent.validate_experiment_config(config)
    assert any("new run_id" in e for e in errors)


def test_other_drivers_get_a_planner_free_default_deadline(episodes):
    class Replay(adapter.ApolloRoboticsAgent):
        driver = "replay"

    agent = Replay()
    agent.setup(episodes[1])  # no KeyError for drivers beyond agent/direct
    assert agent.config["timeout"] == adapter.DEFAULT_PLANNER_FREE_TIMEOUT_S


# --- worker-side identity and recipe facts ------------------------------------


def test_untracked_code_in_a_package_marks_its_checkout_dirty(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    package = repo / "fakepkg_e2"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (repo / "notes.txt").write_text("outside the package")
    (repo / ".gitignore").write_text("__pycache__/\n")  # as in Apollo/Core/Diana
    git = ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", ".gitignore", "fakepkg_e2/__init__.py"], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    monkeypatch.syspath_prepend(str(repo))
    assert worker.code_identity(("fakepkg_e2",))["fakepkg_e2"]["dirty"] is False
    (package / "patch.py").write_text("x = 1\n")  # untracked but importable
    assert worker.code_identity(("fakepkg_e2",))["fakepkg_e2"]["dirty"] is True


def test_reportability_checks_worker_and_imported_robotics_checkouts(tmp_path, monkeypatch):
    from types import ModuleType

    from alphadiana.data_preprocess.robotics import protocols

    primary = tmp_path / "alphadiana" / "__init__.py"
    script = tmp_path / "runner/alphadiana_robotics/_diana/integrations/apollo/robotics_worker.py"
    child = tmp_path / "child/alphadiana_robotics/_diana/data_preprocess/robotics/protocols/__init__.py"
    for path in (primary, script, child):
        path.parent.mkdir(parents=True)
        path.write_text("")

    git = ["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)

    package = ModuleType("alphadiana")
    package.__file__ = str(primary)
    monkeypatch.setitem(sys.modules, "alphadiana", package)
    monkeypatch.setattr(worker, "__file__", str(script))
    monkeypatch.setattr(protocols, "__file__", str(child))

    identity = worker.code_identity(("alphadiana",))
    assert gate.check_code(identity) == identity
    sources = {source["path"]: source for source in identity["alphadiana"]["robotics_sources"]}
    assert set(sources) == {str(script.parents[3]), str(child.parents[4])}

    child.with_name("untracked.py").write_text("value = 1\n")
    with pytest.raises(ValueError, match="child.*uncommitted changes"):
        gate.check_code(worker.code_identity(("alphadiana",)))

    import importlib.metadata

    def no_diana_metadata(name):
        raise importlib.metadata.PackageNotFoundError(name)

    exported = tmp_path.parent / "source-export" / "alphadiana"
    exported.mkdir(parents=True)
    package.__file__ = str(exported / "__init__.py")
    monkeypatch.setattr(importlib.metadata, "version", no_diana_metadata)
    with pytest.raises(ValueError, match="alphadiana has neither a Git commit nor a package version"):
        gate.check_code(worker.code_identity(("alphadiana",)))


def test_recipe_facts_capture_observation_and_model_settings():
    assert worker._observation({"enable_calibration": True}) == {
        "enable_depth": None,
        "enable_calibration": True,
    }
    identity = worker._runtime_identity(
        {
            "model": "qwen3.8-27b-fp8",
            "sampling": {"temperature": 1.0, "top_p": 0.95, "api_key": "sk-x"},
            "reasoning_effort": "medium",
            "backend": {
                "options": {"base_url": "http://127.0.0.1:19400/v1", "token": "t"}
            },
        }
    )
    assert identity == {
        "base_url": "http://127.0.0.1:19400/v1",
        "model": "qwen3.8-27b-fp8",
        "sampling": {"temperature": 1.0, "top_p": 0.95},
        "reasoning_effort": "medium",
    }


# --- review 3: phantom reservations, host start rate, runner termination ------

DEAD = 999_999


def _owned_pool(ledger, now, waits, owner, config=SLOTS, **options):
    return _pool(
        ledger,
        now,
        waits,
        config,
        owner=owner,
        alive=lambda pid, start: pid != DEAD,
        **options,
    )


def test_a_dead_runs_future_reservations_are_reclaimed(tmp_path):
    now, waits = [1000.0], []
    config = {**SLOTS, "per_gpu": 3}
    dead = _owned_pool(tmp_path, now, waits, (DEAD, 1), config)
    for _ in range(3):  # reserves GPU 0 at 1000, 1180 and 1360, then dies
        dead.acquire()
    for handles in dead._held.values():  # its flocks die with it
        for fd in handles:
            os.close(fd)
    waits.clear()
    live = _owned_pool(tmp_path, now, waits, (os.getpid(), 7), config)
    slot = live.acquire()
    # Only its past start (1000) still counts; 1180 and 1360 were phantoms.
    assert slot.gpu == 0 and waits == [180.0]
    ledger = json.loads((tmp_path / "starts.json").read_text())
    assert [(e["t"], e["pid"]) for e in ledger["reservations"]] == [
        (1000.0, DEAD),
        (1180.0, os.getpid()),
    ]


def test_a_live_runs_future_reservations_still_count(tmp_path):
    now, waits = [1000.0], []
    config = {**SLOTS, "per_gpu": 3}
    first = _owned_pool(tmp_path, now, waits, (os.getpid(), 7), config)
    first.acquire(), first.acquire()  # 1000 and 1180 (future, owner alive)
    waits.clear()
    second = _owned_pool(tmp_path, now, waits, (os.getpid(), 8), config)
    second.acquire()
    assert waits == [360.0]


def test_an_abandoned_wait_leaves_no_reservation_or_slot(tmp_path):
    now = [0.0]
    pool = None

    def interrupted(seconds):
        pool.cancel()

    pool = _owned_pool(tmp_path, now, [], (os.getpid(), 7), sleep=interrupted)
    pool.acquire()  # first start: no wait
    with pytest.raises(SlotsCancelled):
        pool.acquire()  # waits 180 s on GPU 0, then the run terminates
    ledger = json.loads((tmp_path / "starts.json").read_text())
    assert [e["t"] for e in ledger["reservations"]] == [0.0]
    assert pool.free_count == len(pool) - 1


def test_reservations_name_a_real_process():
    if sys.platform == "darwin":
        import psutil

        start = round(psutil.Process().create_time() * 1_000_000)
    else:
        stat = Path(f"/proc/{os.getpid()}/stat").read_text()
        start = int(stat[stat.rindex(")") + 2 :].split()[19])
    assert owner_alive(os.getpid(), start)
    assert not owner_alive(os.getpid(), None)
    assert not owner_alive(os.getpid(), start + 1)  # a reused PID is another owner


def test_a_legacy_ledger_is_ignored(tmp_path):
    legacy = {"gpu": {"0": 9e9}, "host": [9e9]}
    (tmp_path / "starts.json").write_text(json.dumps(legacy))
    now, waits = [0.0], []
    _owned_pool(tmp_path, now, waits, (os.getpid(), 7)).acquire()
    assert waits == []


def test_the_host_start_rate_is_configurable(tmp_path):
    config = {
        **SLOTS,
        "gpus": [0, 1, 2, 3, 4],
        "per_gpu": 1,
        "host_max_starting": 4,
        "host_starting_s": 240,
    }
    policy = slot_policy(config)
    assert policy == {
        "stagger_s": 180.0,
        "host_max_starting": 4,
        "host_starting_s": 240.0,
    }
    now, waits = [0.0], []
    pool = _owned_pool(
        tmp_path,
        now,
        waits,
        (os.getpid(), 7),
        config,
        max_starting=policy["host_max_starting"],
        host_starting_s=policy["host_starting_s"],
    )
    for _ in range(5):
        pool.acquire()
    assert waits == [240.0]  # four start together, the fifth waits the window


@pytest.mark.parametrize(
    "change",
    [{"host_max_starting": 0}, {"host_max_starting": 2.5}, {"host_starting_s": -1}],
)
def test_invalid_host_start_rates_are_refused(change):
    with pytest.raises(ValueError):
        parse_gpu_slots({**SLOTS, **change})


def test_the_start_rate_reaches_the_pool_and_every_record(
    episodes, monkeypatch, fast_slots, gate_inputs
):
    tasks, settings = episodes
    seen = {}

    def pool(*args, **kwargs):
        seen.update(kwargs)
        kwargs.update(probe=lambda slot: True, poll_s=0.001, host_starting_s=0)
        return SlotPool(*args, **kwargs)

    monkeypatch.setattr(adapter, "SlotPool", pool)
    monkeypatch.setattr(adapter, "run_native", lambda *a, **k: None)
    _, setup, _, checked = gate_inputs
    _bind_recipes(monkeypatch, checked, settings)
    slots = {**fast_slots, "host_max_starting": 4, "host_starting_s": 120}
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(
        {
            **settings,
            "gpu_slots": slots,
            "reportable": True,
            "rd_setup_result": str(setup),
        }
    )
    assert (seen["max_starting"], seen["host_starting_s"]) == (4, 120.0)
    response = agent.solve(tasks[0])
    expected = {"stagger_s": 0.0, "host_max_starting": 4, "host_starting_s": 120.0}
    assert response.metadata["robotics_slot_policy"] == expected
    assert response.metadata["robotics_provenance"]["slot_policy"] == expected


LAUNCHER = "\n".join(
    [
        "import os, signal, sys, time",
        "d = os.environ['FAKE_DIR']",
        "def stop(*_):",
        "    time.sleep(0.5)  # rd-sim container teardown",
        "    open(os.path.join(d, 'launcher-terminated'), 'w').close()",
        "    sys.exit(0)",
        "signal.signal(signal.SIGTERM, stop)",
        "open(os.path.join(d, 'launcher-ready'), 'w').close()",
        "time.sleep(120)",
    ]
)
FAKE_WORKER = "\n".join(
    [
        "#!{python}",
        "import os, signal, subprocess, sys, time",
        "d = os.environ['FAKE_DIR']",
        "# Like Apollo's managed backend: the launcher sits in its own session.",
        "subprocess.Popen(",
        "    [sys.executable, '-c', {launcher!r}, 'rdsim_launch.py', '-m', 'w'],",
        "    start_new_session=True,",
        ")",
        "def stop(*_):",
        "    open(os.path.join(d, 'worker-terminated'), 'w').close()",
        "    sys.exit(1)",
        "signal.signal(signal.SIGTERM, stop)",
        "time.sleep(120)",
    ]
)


def test_begin_termination_signals_workers_without_blocking(episodes, fast_slots):
    tasks, settings = episodes
    agent = adapter.ApolloRoboticsAgent()
    agent.setup({**settings, "gpu_slots": fast_slots})
    signalled = []
    agent._inflight["x"] = SimpleNamespace(signal=lambda: signalled.append(1))
    started = time.monotonic()
    agent.begin_termination()
    assert time.monotonic() - started < 1.0
    assert signalled == [1] and agent.terminating
    agent._inflight.clear()
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as refused:
        agent.solve(tasks[0])  # no new episode after the signal
    metadata = refused.value.partial_response.metadata
    assert metadata["infra_reason"] == "runner_terminated"


def test_a_terminating_run_does_not_wait_out_a_quarantine(tmp_path):
    now, waits, reclaimed = [0.0], [], []
    busy = [True]

    def reclaim(slot):
        reclaimed.append(slot)
        busy[0] = False  # killing the leftover rd-sim frees the port

    pool = _pool(
        tmp_path,
        now,
        waits,
        probe=lambda slot: not busy[0],
        reclaim=reclaim,
        poll_s=10.0,
    )
    slot = pool.acquire()
    pool.cancel()
    assert pool.release(slot) is True
    assert reclaimed == [slot] and sum(waits) <= 1.0


@pytest.mark.parametrize(
    "signum,raised",
    [(signal.SIGTERM, SystemExit), (signal.SIGINT, KeyboardInterrupt)],
)
def test_runner_signal_cancels_dispatch_then_redelivers(signum, raised):
    from alphadiana.workflows.termination import graceful_termination

    calls = []
    agent = SimpleNamespace(
        terminates_on_signal=True,
        termination_bound_s=60,
        begin_termination=lambda: calls.append("begin"),
    )
    cancel = threading.Event()
    if signum == signal.SIGTERM:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
    with pytest.raises(raised) as exit_info:
        with graceful_termination(agent, cancel):
            os.kill(os.getpid(), signum)
            time.sleep(0.1)  # the handler runs here; the block still finishes
            calls.append("drained")
    assert cancel.is_set() and calls == ["begin", "drained"]
    if raised is SystemExit:
        assert exit_info.value.code == 143


def test_agents_without_workers_keep_default_signal_handling():
    from alphadiana.workflows.termination import graceful_termination

    before = signal.getsignal(signal.SIGTERM)
    with graceful_termination(SimpleNamespace(), threading.Event()):
        assert signal.getsignal(signal.SIGTERM) is before


DRIVER = "\n".join(
    [
        "import sys",
        "from pathlib import Path",
        "import alphadiana as ad",
        "from alphadiana.benchmarks.robotics.benchmark import LiberoProBenchmark",
        "out, fake, recipe = sys.argv[1:4]",
        "spec = {'suites': ['libero_spatial_task'], 'task_indices': [7, 8], 'seed': 2}",
        "tasks = LiberoProBenchmark().load_tasks(spec)",
        "ad.runner(",
        "    output_dir=out, run_id='sigterm-e2e', redo_all=True, task_retries=0",
        ").compute(",
        "    data=ad.dataset('liberopro', **spec),",
        "    agent=ad.agent(",
        "        'apollo_robotics',",
        "        version='robotics-api.v1',",
        "        python_executable=fake,",
        "        config_paths={t.task_id: recipe for t in tasks},",
        "        timeout=600,",
        "    ),",
        "    scorer=ad.scorer.create('apollo_robotics_episode'),",
        ")",
    ]
)


def test_sigterm_to_the_runner_records_the_inflight_episode_and_exits_in_bound(
    tmp_path,
):
    """End to end: a real Diana Runner process receives SIGTERM mid-episode."""
    fake = tmp_path / "fake-python"
    fake.write_text(FAKE_WORKER.format(python=sys.executable, launcher=LAUNCHER))
    fake.chmod(0o755)
    driver = tmp_path / "driver.py"
    driver.write_text(DRIVER)
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text("# constructed recipe\n")
    out = tmp_path / "results"
    runner = subprocess.Popen(
        [sys.executable, str(driver), str(out), str(fake), str(recipe)],
        env={**os.environ, "FAKE_DIR": str(tmp_path)},
        stdout=subprocess.DEVNULL,
        stderr=(tmp_path / "runner.log").open("w"),
    )
    try:
        deadline = time.monotonic() + 120
        while not (tmp_path / "launcher-ready").exists():
            assert runner.poll() is None, (tmp_path / "runner.log").read_text()[-3000:]
            assert time.monotonic() < deadline, "the episode never started"
            time.sleep(0.1)
        signalled = time.monotonic()
        runner.send_signal(signal.SIGTERM)
        code = runner.wait(timeout=adapter.ApolloRoboticsAgent.termination_bound_s + 30)
        elapsed = time.monotonic() - signalled
    finally:
        if runner.poll() is None:
            runner.kill()
    assert code == 143, (tmp_path / "runner.log").read_text()[-3000:]
    assert elapsed < adapter.ApolloRoboticsAgent.termination_bound_s
    assert (tmp_path / "worker-terminated").exists()
    assert (tmp_path / "launcher-terminated").exists()  # graceful rd-sim teardown
    rows = [
        json.loads(line)
        for line in (out / "sigterm-e2e.jsonl").read_text().splitlines()
        if line.strip()
    ]
    assert len(rows) == 1  # the in-flight episode; the next one never started
    record = rows[0]
    assert record["metadata"]["robotics_outcome"] == "infra_invalid"
    assert record["metadata"]["infra_reason"] == "runner_terminated"
    assert record["correct"] is None and record["score"] is None
    assert record["score_status"] == "runtime_error"


def test_protocol_halt_releases_staggered_work(episodes, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    tasks, settings = episodes
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(
        {
            **settings,
            "gpu_slots": {
                "gpus": [0],
                "per_gpu": 2,
                "worker_port_base": 19200,
                "ledger_dir": str(tmp_path / "ledger"),
                "stagger_s": 60,
                "host_starting_s": 0,
            },
        }
    )
    first_started, waiting = threading.Event(), threading.Event()
    agent.slots._probe = lambda slot: True
    sleep = agent.slots._sleep

    def wait_for_slot(seconds):
        waiting.set()
        sleep(seconds)

    monkeypatch.setattr(agent.slots, "_sleep", wait_for_slot)
    starts = []

    def refuse(argv, **options):
        starts.append(argv)
        first_started.set()
        assert waiting.wait(5)
        (options["cwd"] / "protocol_error.json").write_text("{}")
        raise RuntimeError("wrong case")

    monkeypatch.setattr(adapter, "run_native", refuse)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(agent.solve, tasks[0])
        assert first_started.wait(5)
        second = pool.submit(agent.solve, tasks[1])
        for future in (first, second):
            with pytest.raises(adapter.ApolloRoboticsProtocolError) as error:
                future.result(timeout=6)
            assert (
                error.value.partial_response.metadata["robotics_outcome"]
                == "protocol_error"
            )
    assert len(starts) == 1
    assert agent.slots.free_count == 2


def test_clean_shutdown_disarms_watchdog():
    program = """
import os, signal, threading, time
from types import SimpleNamespace
from alphadiana.workflows.termination import graceful_termination
agent = SimpleNamespace(terminates_on_signal=True, termination_bound_s=0.15,
                        begin_termination=lambda: None)
try:
    with graceful_termination(agent, threading.Event()):
        os.kill(os.getpid(), signal.SIGINT)
except KeyboardInterrupt:
    pass
time.sleep(0.4)
"""
    subprocess.run([sys.executable, "-c", program], check=True, timeout=5)


def test_worker_refuses_changed_inherited_recipe(tmp_path):
    config_module = pytest.importorskip("alphaapollo.workflows.config")
    pytest.importorskip("hydra")
    child, parent = tmp_path / "case.yaml", tmp_path / "method.yaml"
    child.write_text("defaults: [method, _self_]\n")
    parent.write_text("enable_depth: false\n")
    digest = worker._composed_digest(config_module.compose_config_mapping(child))
    request = {
        "config_path": str(child),
        "config_sha256": hashlib.sha256(child.read_bytes()).hexdigest(),
        "composed_sha256": digest,
    }
    parent.write_text("enable_depth: true\n")
    with pytest.raises(ValueError, match="Resolved Apollo recipe changed"):
        worker._admit(request, None, None)
