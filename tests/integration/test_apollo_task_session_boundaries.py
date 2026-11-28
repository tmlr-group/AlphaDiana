"""Bind one loaded recipe and own task sessions before any provider starts."""

import copy
import json
import os
import threading
import time

import pytest

from tests.integration.test_bio_apollo_evaluation import (
    adapter,
    apollo_task as apollo_task,
    recipe,
)

from alphadiana.harness.apollo.agent import ApolloAgent
from alphadiana.harness.pi.tool_session import TaskToolSession
from alphadiana.testing.bio_pi_fixture import tool_session_config


def wrapped_session(fixture, marker, *, delay=0):
    config = tool_session_config(fixture, max_calls=3)
    args = config["server"]["args"]
    wrapper = (
        "import os,sys,time;from pathlib import Path;"
        "Path(sys.argv[1]).write_text(str(os.getpid()));"
        "time.sleep(float(sys.argv[2]));"
        "os.execv(sys.executable,[sys.executable,*sys.argv[3:]])"
    )
    config["server"]["args"] = ["-c", wrapper, str(marker), str(delay), *args]
    return config


def test_closed_apollo_does_not_start_task_provider(tmp_path, apollo_task):
    fixture, _, public, requests = apollo_task
    marker = tmp_path / "started"
    agent = adapter(tmp_path, fixture, tool_session=wrapped_session(fixture, marker))
    agent.teardown()
    with pytest.raises(RuntimeError, match="closed"):
        agent.solve(public)
    assert not marker.exists()
    assert not requests


def test_apollo_refuses_recipe_rewrite_during_setup(tmp_path, monkeypatch):
    import alphaapollo.execution as execution

    path = tmp_path / "solver.json"
    original = recipe(tmp_path)
    changed = copy.deepcopy(original)
    changed["runtimes"]["solver"]["options"]["model"] = "changed"
    path.write_text(json.dumps(original))
    load = execution.load_run_config
    calls = []

    def rewrite_after_load(value):
        loaded = load(value)
        calls.append(value)
        path.write_text(json.dumps(changed))
        return loaded

    monkeypatch.setattr(execution, "load_run_config", rewrite_after_load)
    agent = ApolloAgent()
    with pytest.raises(ValueError, match="recipe changed"):
        agent.setup({"config_path": path, "output_root": tmp_path / "out"})
    agent.teardown()
    assert len(calls) == 1


def test_apollo_identity_uses_the_config_it_loaded(tmp_path, monkeypatch):
    import alphaapollo.execution as execution
    from alphaapollo.workflows.config import config_digest

    path = tmp_path / "solver.json"
    config = recipe(tmp_path)
    config["runtimes"]["solver"]["options"]["model"] = "${oc.env:BOUNDARY_MODEL}"
    path.write_text(json.dumps(config))
    monkeypatch.setenv("BOUNDARY_MODEL", "first-model")
    load = execution.load_run_config
    calls = []

    def change_environment_after_load(value):
        loaded = load(value)
        calls.append(config_digest(loaded))
        monkeypatch.setenv("BOUNDARY_MODEL", "later-model")
        return loaded

    monkeypatch.setattr(execution, "load_run_config", change_environment_after_load)
    agent = ApolloAgent()
    agent.setup({"config_path": path, "output_root": tmp_path / "out"})
    try:
        assert len(calls) == 1
        assert agent.execution_identity()["resolved_recipe_digest"] == calls[0]
        assert agent.execution_identity()["resolved_recipe_digest"] == config_digest(
            agent._config
        )
    finally:
        agent.teardown()


def test_apollo_snapshots_nested_operator_session(tmp_path, apollo_task):
    fixture, _, public, requests = apollo_task
    config = tool_session_config(fixture, max_calls=3)
    agent = adapter(tmp_path, fixture, tool_session=config)
    identity = copy.deepcopy(agent.execution_identity())
    config["max_calls"] = 0
    config["server"]["args"].append("--invalid-later-argument")
    try:
        response = agent.solve(public)
    finally:
        agent.teardown()
    assert response.metadata["mcp_tool_session"]["max_calls"] == 3
    assert response.metadata["mcp_tool_session"]["status"] == "closed"
    assert agent.execution_identity() == identity
    assert len(requests) == 2


@pytest.mark.parametrize("cancel_before_enter", [False, True])
def test_apollo_cancels_owned_task_session_during_startup(
    tmp_path, apollo_task, monkeypatch, cancel_before_enter
):
    fixture, _, public, requests = apollo_task
    marker = tmp_path / "started"
    agent = adapter(
        tmp_path, fixture, tool_session=wrapped_session(fixture, marker, delay=30)
    )
    admitted = threading.Event()
    enter_allowed = threading.Event()
    enter = TaskToolSession.__enter__
    outcomes = []

    def delayed_enter(session):
        admitted.set()
        assert enter_allowed.wait(5)
        return enter(session)

    if cancel_before_enter:
        monkeypatch.setattr(TaskToolSession, "__enter__", delayed_enter)

    def solve():
        try:
            outcomes.append(agent.solve(public))
        except Exception as error:
            outcomes.append(error)

    thread = threading.Thread(target=solve)
    thread.start()
    try:
        if cancel_before_enter:
            assert admitted.wait(5)
        else:
            deadline = time.monotonic() + 5
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert marker.exists()
        agent.cancel()
        enter_allowed.set()
        # MCP closes stdin, waits its two-second grace period, then terminates.
        thread.join(5)
        assert not thread.is_alive(), "cancel left the task provider running"
        assert len(outcomes) == 1 and isinstance(outcomes[0], Exception)
        assert not requests
        if marker.exists():
            pid = int(marker.read_text())
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.01)
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
        if cancel_before_enter:
            assert not marker.exists()
    finally:
        enter_allowed.set()
        agent.teardown()
        if thread.is_alive() and marker.exists():
            try:
                os.kill(int(marker.read_text()), 15)
            except ProcessLookupError:
                pass
        thread.join(8)
        assert not thread.is_alive()


def test_apollo_cancel_stops_inflight_mcp_provider(tmp_path, apollo_task):
    fixture, _, public, requests = apollo_task
    marker = tmp_path / "tool-call-started"
    config = tool_session_config(fixture, max_calls=3, timeout_s=30)
    original_args = config["server"]["args"]
    assert original_args[0] == "-m"
    wrapper = """
import os,runpy,sys,time
from pathlib import Path
import alphadiana.testing.bio_pi_fixture as fixture
marker=Path(sys.argv[1]);module=sys.argv[2];args=sys.argv[3:]
original=fixture.make_executor
def slow_executor(config):
    inner=original(config)
    execute=inner.execute
    def slow(*args, **kwargs):
        marker.write_text(str(os.getpid()))
        time.sleep(30)
        return execute(*args, **kwargs)
    inner.execute=slow
    return inner
fixture.make_executor=slow_executor
sys.argv=[module,*args]
runpy.run_module(module,run_name="__main__")
"""
    config["server"]["args"] = ["-c", wrapper, str(marker), *original_args[1:]]
    agent = adapter(tmp_path, fixture, tool_session=config)
    outcomes = []

    def solve():
        try:
            outcomes.append(agent.solve(public))
        except Exception as error:
            outcomes.append(error)

    thread = threading.Thread(target=solve)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists(), outcomes
        pid = int(marker.read_text())
        agent.cancel()
        thread.join(5)
        assert not thread.is_alive(), (
            "cancel did not interrupt the in-flight MCP request"
        )
        assert len(outcomes) == 1 and isinstance(outcomes[0], Exception)
        assert len(requests) == 1
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
        receipt = outcomes[0].partial_response.metadata["mcp_tool_session"]
        assert receipt["status"] == "failed"
        assert receipt["actual_calls"] == 1 and receipt["successful_calls"] == 0
    finally:
        agent.teardown()
        if thread.is_alive() and marker.exists():
            try:
                os.kill(int(marker.read_text()), 15)
            except ProcessLookupError:
                pass
        thread.join(8)
        assert not thread.is_alive()
