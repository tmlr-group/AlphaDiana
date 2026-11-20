"""Constructed contracts for concurrent RoboDojo episodes, infra-invalid
classification, labelled replacement attempts and the reporting gate.

No simulator, GPU or Apollo process runs here; real-GPU checks are separate.
"""

import json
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
    parse_gpu_slots,
)
from alphadiana.results.attempts import AttemptAuthority, TrackedRedoError

SLOTS = {"gpus": [0, 1], "per_gpu": 2, "worker_port_base": 19200, "stagger_s": 180}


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
        [_record("a"), _record("b", {"role": "primary"}), _record("b", replacement)]
    )
    assert [r["task_id"] for r in split["primary"]] == ["a", "b"]
    assert [r["task_id"] for r in split["replacements"]] == ["b"]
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
    setup = _write(
        tmp_path / "setup-result.json",
        {"verdict": "usable", "release": "rc1.4.5", "render_class": "rtx", "gpus": "0"},
    )
    launch = _write(
        tmp_path / "launch.json",
        {
            "rd_sim": "/r/rd-sim",
            "robodojo_revision": "fbfbbcb",
            "image_sha256": "a" * 64,
        },
    )
    monkeypatch.setenv("RDSIM_LAUNCH_CONFIG", str(launch))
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
        "runtimes": {"planner": {"type": "openai", "model": "qwen3.8-27b-fp8"}},
    }
    clean = {"path": "/src/alphaapollo", "commit": "1" * 40, "dirty": False}
    checked = {
        "recipes": {"/r.yaml": summary},
        "code": {"alphaapollo": clean, "alphacore": clean},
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
    assert set(provenance["code"]) == {"alphaapollo", "alphacore", "alphadiana"}
    assert provenance["recipes"]["/r.yaml"]["runtimes"]["planner"]["model"] == (
        "qwen3.8-27b-fp8"
    )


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
    config, setup, *_ = gate_inputs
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
