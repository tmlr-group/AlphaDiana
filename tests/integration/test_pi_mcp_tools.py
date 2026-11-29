"""Real Pi + MCP acceptance with a deterministic local model, never paid inference."""

import json
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native.deploy import bridge
from alphadiana.harness.pi.agent import PiAgent
from alphadiana.harness.pi.tool_session import TaskToolSession, ToolSessionError


@pytest.fixture(autouse=True)
def optional_mcp_dependencies():
    pytest.importorskip("mcp")
    pytest.importorskip("jsonschema")


@contextmanager
def task_model(tool_name="echo", arguments=None):
    """Request one declared function, then return its observed tool result."""
    requests = []
    if arguments is None:
        arguments = {"text": "MCP_ROUNDTRIP_OK"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            results = [m for m in request["messages"] if m.get("role") == "tool"]
            message = {"role": "assistant"}
            if results:
                message["content"] = str(results[-1]["content"])
                finish = "stop"
            else:
                message.update(
                    content=None,
                    tool_calls=[
                        {
                            "id": "task-fixture-call",
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                )
                finish = "tool_calls"
            usage = {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
            if request.get("stream"):
                if "tool_calls" in message:
                    message["tool_calls"][0]["index"] = 0
                chunks = [
                    {
                        "id": "fixture",
                        "object": "chat.completion.chunk",
                        "created": 1,
                        "model": request["model"],
                        "choices": [
                            {"index": 0, "delta": delta, "finish_reason": reason}
                        ],
                        "usage": usage if reason else None,
                    }
                    for delta, reason in ((message, None), ({}, finish))
                ]
                body = "".join(
                    "data: " + json.dumps(chunk) + "\n\n" for chunk in chunks
                )
                body += "data: [DONE]\n\n"
                content_type = "text/event-stream"
            else:
                body = json.dumps(
                    {
                        "id": "fixture",
                        "object": "chat.completion",
                        "created": 1,
                        "model": request["model"],
                        "usage": usage,
                        "choices": [
                            {"index": 0, "message": message, "finish_reason": finish}
                        ],
                    }
                )
                content_type = "application/json"
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def tool_settings(tmp_path):
    return {
        "server": {
            "command": sys.executable,
            "args": [
                str(Path(__file__).parents[1] / "fixtures" / "mcp_task_server.py")
            ],
            "env": {"FIXTURE_PID": str(tmp_path / "mcp.pid")},
        },
        "tool_ids": ["echo", "fail", "slow"],
        "max_calls": 3,
        "call_timeout_s": 5,
    }


@pytest.fixture
def single_cell_settings(tmp_path):
    anndata = pytest.importorskip("anndata")
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    cells = anndata.AnnData(
        obs=pd.DataFrame(
            {
                "perturbation": ["control", "treated"] * 3,
                "celltype": ["a", "b", "a", "a", "b", "b"],
                "leiden": ["0", "0", "0", "1", "1", "1"],
            },
            index=[f"cell-{i}" for i in range(6)],
        ),
        obsm={"X_emb": np.array([[0, 0], [0, 1], [1, 0], [5, 5], [5, 6], [6, 5]])},
    )
    path = tmp_path / "cells.h5ad"
    cells.write_h5ad(path)
    return cells, {
        "server": {
            "command": sys.executable,
            "args": [
                "-m", "alphadiana.harness.pi.single_cell_mcp", str(path),
                "--artifact-id", "public-demo", "--groupby", "perturbation",
                "--distance-embedding", "X_emb", "--label-key", "celltype",
            ],
            "cwd": str(Path(__file__).parents[2]),
        },
        "tool_ids": ["single_cell_energy_distance", "single_cell_clustering_scores"],
        "max_calls": 4,
        "call_timeout_s": 5,
    }


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize(
    "server_module", ["alphadiana.harness.pi.single_cell_mcp", "alphadiana.bio.single_cell_mcp"]
)
def test_single_cell_tool_direct_parity_and_grants(single_cell_settings, index, server_module):
    from alphadiana.analysis.cell_embedding import measure_embedding_clusters
    from alphadiana.analysis.energy_distance import pairwise_energy_distance

    cells, settings = single_cell_settings
    settings["server"]["args"][1] = server_module
    tool, denied = settings["tool_ids"][index], settings["tool_ids"][1 - index]
    groups = ["treated", "control"]
    arguments = {"groups": groups} if index == 0 else {}
    with TaskToolSession(settings, task_id="cells", tool_ids=[tool]) as session:
        assert session.call("denied", denied, {})["error"] == "tool_not_granted"
        assert session.call("path", tool, {"path": "other.h5ad"})["error"] == "invalid_arguments"
        if index == 0:
            assert session.call("large", tool, {"groups": ["control"] * 33})["error"] == "invalid_arguments"
        reply = session.call("measure", tool, arguments)
    session.raise_if_failed()
    assert session.receipt()["actual_calls"] == 1
    result = reply["result"]["structuredContent"]
    assert result["artifact"] == {"artifact_id": "public-demo", "n_cells": 6}
    if index == 0:
        direct = pairwise_energy_distance(cells, obsm_key="X_emb", groups=groups)
        assert result["groups"] == direct.index.tolist()
        assert result["matrix"] == direct.to_numpy().tolist()
    else:
        assert result["scores"] == measure_embedding_clusters(cells, label_key="celltype")


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_BIN"), reason="Set ALPHADIANA_PI_BIN to pinned Pi"
)
@pytest.mark.parametrize("index", [0, 1])
def test_real_pi_single_cell_tools_match_direct_call(tmp_path, single_cell_settings, index, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    _, settings = single_cell_settings
    tool = settings["tool_ids"][index]
    arguments = {"groups": ["treated", "control"]} if index == 0 else {}
    with TaskToolSession(settings, task_id="direct", tool_ids=[tool]) as direct:
        expected = direct.call("measure", tool, arguments)["result"]["structuredContent"]
    with task_model(tool, arguments) as (port, requests):
        with TaskToolSession(settings, task_id="pi", tool_ids=[tool]) as session:
            result = bridge.pi_run(
                {
                    "config": {
                        "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
                        "model": "fixture",
                        "api_base": f"http://127.0.0.1:{port}/v1",
                        "timeout": 30,
                    },
                    "problem": "Run the granted single-cell analysis.",
                    "work_dir": str(tmp_path),
                    "tool_session": session.stage(tmp_path),
                }
            )
        session.raise_if_failed(require_ready=True)
    assert result["finish_reason"] == "stop"
    assert [item["function"]["name"] for item in requests[0]["tools"]] == [tool]
    payload = session.receipt()["calls"][0]["result"]["structuredContent"]
    assert payload == expected


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_BIN"), reason="Set ALPHADIANA_PI_BIN to pinned Pi"
)
@pytest.mark.parametrize("tool_name", ["echo", "fail"])
def test_real_pi_bridge_tool_roundtrip(tmp_path, monkeypatch, tool_settings, tool_name):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with task_model(tool_name) as (port, requests):
        with TaskToolSession(
            tool_settings, task_id="task", tool_ids=[tool_name]
        ) as session:
            client = session.stage(tmp_path)
            response = bridge.pi_run(
                {
                    "config": {
                        "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
                        "model": "fixture",
                        "api_base": f"http://127.0.0.1:{port}/v1",
                        "timeout": 30,
                    },
                    "problem": "Call the granted tool and return its output.",
                    "work_dir": str(tmp_path),
                    "tool_session": client,
                }
            )
        session.raise_if_failed(require_ready=True)
    assert response["finish_reason"] == "stop"
    assert "MCP_ROUNDTRIP_OK" in response["answer"]
    assert len(requests) == 2
    assert [t["function"]["name"] for t in requests[0]["tools"]] == [tool_name]
    assert (
        requests[0]["tools"][0]["function"]["parameters"]
        == session.receipt()["catalog"][0]["inputSchema"]
    )
    receipt = session.receipt()
    assert receipt["actual_calls"] == 1
    assert receipt["calls"][0]["arguments"] == {"text": "MCP_ROUNDTRIP_OK"}
    assert receipt["status"] == "closed"
    assert receipt["failed_calls"] == int(tool_name == "fail")
    assert next(s for s in response["trajectory"] if s["role"] == "tool_result")[
        "is_error"
    ] == (tool_name == "fail")
    assert (tmp_path / "mcp.pid.closed").exists()


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_MCP_IMAGE"),
    reason="Set immutable Pi Podman image",
)
@pytest.mark.parametrize("tool_name", ["echo", "fail", "slow", "crash"])
def test_real_pi_podman_task_roundtrip(tool_settings, tmp_path, tool_name):
    fatal = tool_name in {"slow", "crash"}
    tool_settings["tool_ids"].append("crash")
    if fatal:
        tool_settings["call_timeout_s"] = 1
    with task_model(tool_name) as (port, requests):
        agent = PiAgent()
        agent.setup(
            {
                "image": os.environ["ALPHADIANA_PI_MCP_IMAGE"],
                "model": "fixture",
                "api_base": f"http://host.containers.internal:{port}/v1",
                "timeout": 45,
                "tool_session": tool_settings,
            }
        )
        try:
            task = BenchmarkTask(
                "task",
                "Call the granted tool and return its result.",
                None,
                metadata={"mcp_tool_grants": [tool_name]},
            )
            if fatal:
                with pytest.raises(ToolSessionError) as failure:
                    agent.solve(task)
                response = failure.value.partial_response
                assert response.answer is None
            else:
                response = agent.solve(task)
        finally:
            agent.teardown()
    if not fatal:
        assert "MCP_ROUNDTRIP_OK" in response.answer
    assert len(requests) == 2
    assert response.metadata["mcp_tool_session"]["actual_calls"] == 1
    assert response.metadata["mcp_tool_session"]["status"] == (
        "failed" if fatal else "closed"
    )
    if tool_name != "crash":
        assert (tmp_path / "mcp.pid.closed").exists()
    pid = int((tmp_path / "mcp.pid").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert not agent.runtime.list_ids(
        labels={"alphadiana.execution": agent.execution_id}
    )


@pytest.mark.skipif(
    sys.platform not in {"linux", "darwin"} or not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Native process ownership requires a qualified host and pinned Pi",
)
@pytest.mark.parametrize("tool_name", ["echo", "fail", "slow", "crash"])
def test_real_pi_native_process_task(tool_settings, tmp_path, tool_name):
    fatal = tool_name in {"slow", "crash"}
    tool_settings["tool_ids"].append("crash")
    if fatal:
        tool_settings["call_timeout_s"] = 1
    process_root = tmp_path / "process-root"
    process_root.mkdir(mode=0o700)
    with task_model(tool_name) as (port, requests):
        agent = PiAgent()
        agent.setup(
            {
                "runtime": "process",
                "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
                "process_root": str(process_root),
                "model": "fixture",
                "api_base": f"http://127.0.0.1:{port}/v1",
                "timeout": 45,
                "tool_session": tool_settings,
            }
        )
        task = BenchmarkTask(
            "process-task",
            "Call the granted tool.",
            None,
            metadata={"mcp_tool_grants": [tool_name]},
        )
        try:
            if fatal:
                with pytest.raises(ToolSessionError) as failure:
                    agent.solve(task)
                response = failure.value.partial_response
                assert response.answer is None
            else:
                response = agent.solve(task)
                assert "MCP_ROUNDTRIP_OK" in response.answer
        finally:
            agent.teardown()
    assert len(requests) == 2
    assert response.metadata["mcp_tool_session"]["actual_calls"] == 1
    assert response.metadata["mcp_tool_session"]["status"] == (
        "failed" if fatal else "closed"
    )
    assert not list(process_root.rglob("*.json"))
    assert not list(process_root.glob("diana-harness-*"))
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "mcp.pid").read_text()), 0)


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_BIN")
    or not os.environ.get("ALPHADIANA_APOLLO_PYTHON"),
    reason="Set pinned Pi and an installed Apollo provider Python",
)
@pytest.mark.parametrize("container", [False, True])
def test_installed_apollo_mcp_direct_and_real_pi(tmp_path, monkeypatch, container):
    if container and not os.environ.get("ALPHADIANA_PI_MCP_IMAGE"):
        pytest.skip("Set immutable Pi Podman image")
    provider = os.environ["ALPHADIANA_APOLLO_PYTHON"]
    fixtures = Path(__file__).parents[1] / "fixtures"
    config = tmp_path / "provider.json"
    config.write_text(json.dumps({"root": str(tmp_path / "artifacts")}))
    artifact = json.loads(
        subprocess.check_output(
            [provider, str(fixtures / "mcp_apollo_bio_factory.py"), str(config)],
            text=True,
        )
    )
    settings = {
        "server": {
            "command": provider,
            "args": [
                "-m",
                "alphaapollo.domains.bio.tools.mcp",
                "--factory",
                "mcp_apollo_bio_factory:make_executor",
                "--config",
                str(config),
                "--tools",
                "artifact_get",
                "--max-tool-calls",
                "3",
                "--session-id",
                "{task_session_id}",
            ],
            "env": {"PYTHONPATH": str(fixtures)},
        },
        "tool_ids": ["artifact_get"],
        "max_calls": 3,
    }
    with TaskToolSession(
        settings, task_id="apollo-task", tool_ids=["artifact_get"]
    ) as direct:
        expected = direct.call("direct-call", "artifact_get", artifact)["result"]
        assert expected["isError"] is False
        assert "APOLLO_MCP_ROUNDTRIP_OK" in json.dumps(expected)
    if not container:
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with task_model("artifact_get", artifact) as (port, requests):
        if container:
            agent = PiAgent()
            agent.setup(
                {
                    "image": os.environ["ALPHADIANA_PI_MCP_IMAGE"],
                    "model": "fixture",
                    "api_base": f"http://host.containers.internal:{port}/v1",
                    "timeout": 45,
                    "tool_session": settings,
                }
            )
            try:
                response = asdict(
                    agent.solve(
                        BenchmarkTask(
                            "apollo-task",
                            "Read the granted artifact.",
                            None,
                            metadata={"mcp_tool_grants": ["artifact_get"]},
                        )
                    )
                )
            finally:
                agent.teardown()
            assert not agent.runtime.list_ids(
                labels={"alphadiana.execution": agent.execution_id}
            )
            receipt = response["metadata"]["mcp_tool_session"]
        else:
            with TaskToolSession(
                settings, task_id="apollo-task", tool_ids=["artifact_get"]
            ) as session:
                client = session.stage(tmp_path)
                response = bridge.pi_run(
                    {
                        "config": {
                            "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
                            "model": "fixture",
                            "api_base": f"http://127.0.0.1:{port}/v1",
                            "timeout": 30,
                        },
                        "problem": "Read the granted artifact.",
                        "work_dir": str(tmp_path),
                        "tool_session": client,
                    }
                )
            session.raise_if_failed(require_ready=True)
            receipt = session.receipt()
    assert "APOLLO_MCP_ROUNDTRIP_OK" in response["answer"]
    assert len(requests) == 2
    assert receipt["catalog"] == direct.receipt()["catalog"]
    assert receipt["actual_calls"] == receipt["successful_calls"] == 1
    assert receipt["calls"][0]["arguments"] == artifact
    assert (
        receipt["calls"][0]["result"]["structuredContent"]["stdout"]
        == expected["structuredContent"]["stdout"]
    )


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_MCP_IMAGE"),
    reason="Set immutable Pi Podman image",
)
def test_real_pi_isolated_candidate_and_mcp_share_a_session(tool_settings, tmp_path):
    from alphadiana.harness.native import tree_digest

    # Temporary test roots can be mode 0700. Bind only the selected source tree.
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="pi-mcp-extension-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        candidate = root / "candidate.ts"
        candidate.write_text(
            "export default function (pi) {"
            "pi.on('before_agent_start', (event) => ({"
            "systemPrompt: event.systemPrompt + ' DIANA_CANDIDATE_APPLIED'"
            "}));}\n"
        )
        candidate.chmod(0o644)
        with task_model() as (port, requests):
            agent = PiAgent()
            agent.setup(
                {
                    "image": os.environ["ALPHADIANA_PI_MCP_IMAGE"],
                    "model": "fixture",
                    "api_base": f"http://127.0.0.1:{port}/v1",
                    "api_key": "fixture",
                    "timeout": 45,
                    "network_isolation": True,
                    "max_tool_calls": 1,
                    "max_turns": 4,
                    "tool_session": tool_settings
                    | {"max_calls": 1, "allow_candidate_extensions": True},
                    "candidate_root": str(root),
                    "candidate_entry": candidate.name,
                    "candidate_digest": tree_digest(root),
                }
            )
            try:
                response = agent.solve(
                    BenchmarkTask(
                        "composed-task",
                        "Call the granted tool and return the result.",
                        None,
                        metadata={"mcp_tool_grants": ["echo"]},
                    )
                )
            finally:
                agent.teardown()
    assert "MCP_ROUNDTRIP_OK" in response.answer
    assert len(requests) == 2
    assert "DIANA_CANDIDATE_APPLIED" in str(requests[0]["messages"][0])
    assert [tool["function"]["name"] for tool in requests[0]["tools"]] == ["echo"]
    assert not requests[1].get("tools")
    assert response.metadata["mcp_tool_session"]["actual_calls"] == 1
    assert response.response_json["tool_budget"]["admitted"] == 1
