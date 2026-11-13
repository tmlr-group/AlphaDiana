"""Run-level isolation, failure ordering, and cleanup across OpenClaw tasks."""

import time
from types import SimpleNamespace

import pytest

from alphadiana.results.store import ResultStore
from alphadiana.analysis.export import ReportGenerator
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import AgentResponse
from alphadiana.workflows.setup.components import SandboxRegistry
from alphadiana.scorer.numeric import NumericScorer


def configure_run(
    tmp_path, monkeypatch, *, reuse=False, tainted=False, startup_failure=False
):
    from alphadiana.harness.openclaw import gateway_pool as owner

    monkeypatch.setattr(
        owner, "_OPENCLAW_PROFILE_CACHE_PATH", tmp_path / "profile.json"
    )
    monkeypatch.setattr(
        owner,
        "time",
        SimpleNamespace(
            time=time.time,
            monotonic=time.monotonic,
            strftime=time.strftime,
            gmtime=time.gmtime,
            sleep=lambda _: None,
        ),
    )
    sessions, solved = [], []

    class Session:
        def __init__(self):
            self.sandbox_id = f"session-{len(sessions)}"
            self.closed = self.resets = 0

        def metadata(self):
            return {"sandbox_id": self.sandbox_id, "memory": "2g", "cpus": 0.5}

        def close(self):
            self.closed += 1

        def reset(self):
            self.resets += 1

    class Rock:
        def setup(self, config):
            pass

        def create_session(self):
            session = Session()
            sessions.append(session)
            return session

    class Runtime:
        def __init__(self, config):
            pass

        def ensure_ready(self, session):
            if startup_failure and len(sessions) > 1:
                raise RuntimeError("captured startup failure")
            return {"api_base": f"http://fixture/{session.sandbox_id}"}

    class Agent:
        def setup(self, config):
            self._gateway_pool = list(config.get("gateway_pool", []))

        def solve(self, task, sandbox=None):
            assert sandbox.closed == 0
            solved.append(sandbox.sandbox_id)
            return AgentResponse(
                answer="1",
                raw_output="HEARTBEAT_OK" if tainted and task.task_id == "t0" else "1",
                sandbox_id=sandbox.sandbox_id,
                trajectory=[{"role": "assistant", "content": "1"}],
            )

    import alphadiana.harness.openclaw.runtime as runtime

    monkeypatch.setattr(runtime, "OpenClawRuntimeManager", Runtime)
    monkeypatch.setattr(SandboxRegistry, "get", classmethod(lambda cls, name: Rock))
    config = ExperimentConfig(
        agent_name="openclaw",
        agent_version="fixture",
        benchmark_name="fixture",
        scorer_name="numeric",
        run_id="pool-fixture",
        output_dir=str(tmp_path),
        max_concurrent=1,
        task_retries=0,
        strict_isolation=startup_failure,
        agent_config={
            "rock_agent_config_path": "fixture",
            "openclaw_config_path": "fixture",
            "num_sandboxes": 2 if reuse or startup_failure else 1,
            "reuse_predeployed_sandboxes": reuse,
            "predeploy_stagger_seconds": 0,
            "predeployed_lease_probe": False,
        },
    )
    runner = Runner(config)
    runner.benchmark = SimpleNamespace(
        load_tasks=lambda _: [BenchmarkTask(f"t{i}", "Return 1", "1") for i in range(3)]
    )
    runner.agent = Agent()
    runner.scorer = NumericScorer()
    runner.scorer.setup({})
    runner.result_store = ResultStore(str(tmp_path), config.run_id)
    runner.report_generator = ReportGenerator()
    return runner, sessions, solved


@pytest.mark.parametrize("reuse", [False, True])
def test_task_isolation_reuse_and_final_cleanup(tmp_path, monkeypatch, reuse):
    runner, sessions, solved = configure_run(tmp_path, monkeypatch, reuse=reuse)
    runner.run()
    assert len(solved) == 3
    if reuse:
        assert len(set(solved)) == 2
        assert sum(s.resets for s in sessions) == 3
    else:
        assert len(set(solved)) == 3
        assert not any(s.resets for s in sessions)
    assert all(s.closed == 1 for s in sessions)
    records = runner.result_store.load()
    assert len(records) == 3 and all(
        r["correct"] and r["score_status"] == "valid_scored" for r in records
    )


def test_tainted_response_is_saved_as_failure_before_scoring(tmp_path, monkeypatch):
    runner, sessions, solved = configure_run(tmp_path, monkeypatch, tainted=True)
    runner.run()
    records = {r["task_id"]: r for r in runner.result_store.load()}
    assert records["t0"]["score_status"] != "valid_scored"
    assert (
        records["t0"]["metadata"]["openclaw_integrity_guard_reason"]
        == "heartbeat_trace"
    )
    assert records["t1"]["correct"] and records["t2"]["correct"]
    assert len(set(solved)) == 3
    assert all(s.closed == 1 for s in sessions)


def test_strict_partial_startup_closes_every_created_session(tmp_path, monkeypatch):
    runner, sessions, solved = configure_run(
        tmp_path, monkeypatch, startup_failure=True
    )
    with pytest.raises(RuntimeError, match="strict_isolation=true"):
        runner.run()
    assert not solved
    assert len(sessions) == 4 and all(s.closed == 1 for s in sessions)


@pytest.mark.parametrize("reuse", [False, True])
@pytest.mark.parametrize("requested", [1, 16])
def test_campaign_capacity_bounds_predeploy_standby_and_replacements(
    tmp_path, monkeypatch, reuse, requested
):
    import threading

    runner, sessions, solved = configure_run(tmp_path, monkeypatch, reuse=reuse)
    runner.config.agent_config.update(num_sandboxes=requested, standby_sandboxes=16)
    runner.config.max_concurrent = 16
    runner._attempt_capacity = 2
    runner._attempt_limiter = threading.BoundedSemaphore(2)
    backend = SandboxRegistry.get("rock")
    create = backend.create_session
    lock = threading.Lock()
    state = {"live": 0, "peak": 0}

    def allocate(self):
        session = create(self)
        with lock:
            state["live"] += 1
            state["peak"] = max(state["peak"], state["live"])
        close = session.close

        def close_after_drain():
            threading.Event().wait(0.02)
            close()
            with lock:
                state["live"] -= 1

        session.close = close_after_drain
        return session

    monkeypatch.setattr(backend, "create_session", allocate)
    try:
        summary = runner.run()
        assert summary.valid_scored == 3
        assert len(solved) == 3
        assert state["peak"] <= 2
        assert state["live"] == 0
        assert all(session.closed == 1 for session in sessions)
        assert runner.config.agent_config["num_sandboxes"] == requested
        assert runner.config.agent_config["standby_sandboxes"] == 16
        assert runner.config.max_concurrent == 16
    finally:
        runner.teardown()


def test_uncertain_close_stops_new_campaign_gateway_allocations(tmp_path):
    from alphadiana.harness.openclaw.gateway_pool import OpenClawGatewayPool

    created = []

    def close():
        raise RuntimeError("cleanup outcome unknown")

    backend = SimpleNamespace(
        create_session=lambda: created.append(1) or SimpleNamespace(close=close)
    )
    pool = OpenClawGatewayPool(
        SimpleNamespace(agent_config={}), object(), None, 2, allocation_capacity=1
    )
    session = pool._create_session(backend)
    with pytest.raises(RuntimeError, match="cleanup outcome unknown"):
        session.close()
    with pytest.raises(RuntimeError, match="uncertain resource failure"):
        pool._create_session(backend)
    assert created == [1]


@pytest.mark.parametrize("stop_available", [False, True])
def test_unconfirmed_rock_shutdown_retains_campaign_capacity(
    monkeypatch, stop_available
):
    from alphadiana.harness.environments import rock
    from alphadiana.harness.openclaw.gateway_pool import OpenClawGatewayPool

    stops = []

    async def stop():
        stops.append(1)
        raise RuntimeError("constructed stop failure")

    session = object.__new__(rock.ROCKSession)
    session._sandbox = SimpleNamespace(sandbox_id="owned-rock-fixture")
    if stop_available:
        session._sandbox.stop = stop
    session._admin_base_url = "http://127.0.0.1:18390"
    monkeypatch.setattr(session, "_cleanup_workspace", lambda: None)
    monkeypatch.setattr(rock.time, "sleep", lambda _seconds: None)
    created = []
    backend = SimpleNamespace(create_session=lambda: created.append(1) or session)
    pool = OpenClawGatewayPool(
        SimpleNamespace(agent_config={}), object(), None, 2, allocation_capacity=1
    )
    allocated = pool._create_session(backend)
    with pytest.raises(RuntimeError, match="shutdown"):
        allocated.close()
    assert not pool._allocation_slots.acquire(blocking=False)
    with pytest.raises(RuntimeError, match="uncertain resource failure"):
        pool._create_session(backend)
    assert len(stops) == (3 if stop_available else 0)
    assert created == [1]


def test_campaign_gateway_allocation_wait_observes_cancel():
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from alphadiana.harness.openclaw.gateway_pool import OpenClawGatewayPool

    cancel = threading.Event()
    created = []
    backend = SimpleNamespace(
        create_session=lambda: created.append(1) or SimpleNamespace(close=lambda: None)
    )
    pool = OpenClawGatewayPool(
        SimpleNamespace(agent_config={}), object(), cancel, 2, allocation_capacity=1
    )
    first = pool._create_session(backend)
    with ThreadPoolExecutor(max_workers=1) as workers:
        waiting = workers.submit(pool._create_session, backend)
        cancel.set()
        with pytest.raises(RuntimeError, match="cancelled"):
            waiting.result(timeout=2)
    first.close()
    assert created == [1]


def test_waiting_campaign_allocator_stops_after_uncertain_creation(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from alphadiana.harness.openclaw.gateway_pool import OpenClawGatewayPool

    pool = OpenClawGatewayPool(
        SimpleNamespace(agent_config={}), object(), None, 2, allocation_capacity=1
    )
    creating, waiting, failed = (threading.Event() for _ in range(3))
    acquire = pool._allocation_slots.acquire
    allocation_failed = pool._allocation_failed
    calls = []

    def acquire_slot(*args, **kwargs):
        queued = creating.is_set()
        if queued:
            waiting.set()
        acquired = acquire(*args, **kwargs)
        if queued and acquired:
            assert failed.wait(timeout=2)
        return acquired

    def publish_failure():
        allocation_failed()
        failed.set()

    def create():
        calls.append(1)
        if len(calls) == 1:
            creating.set()
            assert waiting.wait(timeout=2)
            raise RuntimeError("creation outcome unknown")
        return SimpleNamespace(close=lambda: None)

    monkeypatch.setattr(pool._allocation_slots, "acquire", acquire_slot)
    monkeypatch.setattr(pool, "_allocation_failed", publish_failure)
    backend = SimpleNamespace(create_session=create)
    with ThreadPoolExecutor(max_workers=2) as workers:
        creator = workers.submit(pool._create_session, backend)
        assert creating.wait(timeout=2)
        waiter = workers.submit(pool._create_session, backend)
        with pytest.raises(RuntimeError, match="creation outcome unknown"):
            creator.result(timeout=2)
        with pytest.raises(RuntimeError, match="uncertain resource failure"):
            waiter.result(timeout=2)
    assert calls == [1]
    assert not acquire(blocking=False)


@pytest.mark.parametrize("state", ["failure", "cancel", "shutdown"])
@pytest.mark.parametrize("empty", [False, True])
def test_campaign_lease_wait_stops_before_replenishment(state, empty):
    import queue
    import threading
    from alphadiana.harness.openclaw.gateway_pool import OpenClawGatewayPool

    cancel = threading.Event()
    pool = OpenClawGatewayPool(
        SimpleNamespace(agent_config={}), object(), cancel, 10, allocation_capacity=2
    )
    pool._fresh = True
    pool._replacements_in_progress = 1
    replacements = []
    pool._deployer = lambda *args, **kwargs: replacements.append(1)

    def get(**kwargs):
        if state == "failure":
            pool._allocation_failed()
        elif state == "cancel":
            cancel.set()
        else:
            pool._shutdown.set()
        if empty:
            raise queue.Empty
        return object()

    pool._queue = SimpleNamespace(get=get)
    with pytest.raises(RuntimeError, match="uncertain resource failure|cancelled"):
        pool.acquire("waiting-task")
    assert pool._replenish("waiting", "task") == 0
    assert not pool._start_replacement("waiting", "task")
    assert not pool._create_replacement("waiting", "task")
    assert not replacements


def test_runner_drains_after_campaign_gateway_shutdown_failure(tmp_path, monkeypatch):
    import threading
    from alphadiana.harness.openclaw import gateway_pool as owner

    runner, sessions, solved = configure_run(tmp_path, monkeypatch)
    runner.config.agent_config.update(num_sandboxes=2, standby_sandboxes=0)
    runner.config.max_concurrent = 2
    runner._attempt_capacity = 2
    runner._attempt_limiter = threading.BoundedSemaphore(2)
    runner.cancel_event = threading.Event()
    runner.benchmark.load_tasks = lambda _: [
        BenchmarkTask(f"t{i}", "Return 1", "1") for i in range(10)
    ]
    backend = SandboxRegistry.get("rock")
    create = backend.create_session
    solve = runner.agent.solve
    barrier = threading.Barrier(2)
    pools, outcomes = [], []
    initialize = owner.OpenClawGatewayPool.__init__

    def fail_close():
        raise RuntimeError("shutdown could not be confirmed")

    def allocate(self):
        session = create(self)
        session.close_confirmed = fail_close
        return session

    def solve_together(*args, **kwargs):
        response = solve(*args, **kwargs)
        barrier.wait(timeout=2)
        return response

    def capture(self, *args, **kwargs):
        initialize(self, *args, **kwargs)
        pools.append(self)

    monkeypatch.setattr(backend, "create_session", allocate)
    monkeypatch.setattr(runner.agent, "solve", solve_together)
    monkeypatch.setattr(owner.OpenClawGatewayPool, "__init__", capture)

    def run():
        try:
            outcomes.append(runner.run())
        except BaseException as error:
            outcomes.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout=5)
    drained = not thread.is_alive()
    try:
        assert drained
        assert len(outcomes) == 1 and not isinstance(outcomes[0], BaseException)
        assert outcomes[0].valid_scored == 2
        assert len(sessions) == 2 and len(solved) == 2
        records = runner.result_store.load()
        assert len(records) == 10
        assert sum(row["score_status"] == "valid_scored" for row in records) == 2
        assert all(pool._allocation_error for pool in pools)
    finally:
        runner.cancel_event.set()
        for pool in pools:
            pool._shutdown.set()
        thread.join(timeout=3)
        runner.teardown()
