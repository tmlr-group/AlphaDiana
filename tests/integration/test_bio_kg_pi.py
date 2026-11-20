"""Real Pi and Apollo MCP with a deterministic local model, never a paid API.

Set ALPHADIANA_KG_PROVIDER to qualify an operator-prepared real excerpt instead
of the default constructed graph. This verifies evidence transport, not ranking.
Full snapshots may also set KG_EXPECTED_RESULT, KG_DATABASE_TMPDIR and
KG_STARTUP_TIMEOUT_S (each prefixed with ALPHADIANA_) for captured direct-call
evidence, provider scratch storage and the admission timeout.
"""

import hashlib
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


def tool_session_config(bridge, path, config, startup_timeout):
    expected_path = path.with_suffix(".expected.json")
    expected_path.write_text(json.dumps(config, allow_nan=False))
    return {
        "server": bridge,
        "tool_ids": ["bio_kg_query"],
        "max_calls": 1,
        "startup_timeout_s": startup_timeout,
        "files": [{"path": str(path), "expected_path": str(expected_path)}],
    }


def test_kg_generated_configuration_binds_candidate_values(tmp_path):
    pytest.importorskip("alphaapollo.domains.bio.tools.knowledge_graph")
    from alphaapollo.domains.bio.tools.mcp import bio_external_bridge

    from alphadiana.harness.pi.tool_session import (
        TaskToolSession,
        validate_tool_session,
    )

    config = provider_config(tmp_path)
    path = tmp_path / "provider.json"
    path.write_text(json.dumps(config))
    bridge = bio_external_bridge(
        factory="alphaapollo.domains.bio.tools.knowledge_graph:make_kg_executor",
        config=path,
        tool_ids=["bio_kg_query"],
        max_tool_calls=1,
    )
    settings = tool_session_config(bridge, path, config, 15)
    validate_tool_session(settings)
    owner = TaskToolSession(settings, task_id="kg", tool_ids=["bio_kg_query"])
    owner._check_files()
    changed = json.loads(path.read_text())
    changed["candidate_nodes"] = {}
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="configuration changed"):
        owner._check_files()


def provider_config(tmp_path):
    if os.environ.get("ALPHADIANA_KG_PROVIDER"):
        config = json.loads(Path(os.environ["ALPHADIANA_KG_PROVIDER"]).read_text())
        config["artifact_root"] = str(tmp_path / "artifacts")
        return config
    from alphadiana.benchmarks.bio.knowledge_graph import KnowledgeGraphSnapshot
    from alphadiana.data_preprocess.bio.prepare_knowledge_graph import prepare_snapshot

    path = tmp_path / "process.txt"
    path.write_text("A\tPPI\tB\n")
    reference = tmp_path / "approved-process.txt"
    reference.write_text("A\tPPI\tB\n")
    ref = prepare_snapshot(
        [
            {
                "source_id": "pertkge",
                "revision": "constructed-v1",
                "citation_url": "https://example.org/kg",
                "license": "constructed fixture",
                "coverage": "subset",
                "selection": "one constructed edge",
                "format": "pertkge_tsv",
                "inputs": {
                    "process": {
                        "path": str(path),
                        "reference_path": str(reference),
                        "sha256": "sha256:"
                        + hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                },
            }
        ],
        base=tmp_path,
        out=tmp_path / "snapshot",
    )
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        nodes = [graph.lookup("A")["nodes"][0]["node_id"]]
    return {
        "snapshot": ref.model_dump(mode="json"),
        "candidate_nodes": {"TASK_A": nodes},
        "artifact_root": str(tmp_path / "artifacts"),
    }


@pytest.mark.skipif(
    sys.platform != "linux" or not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Requires Linux process ownership and real Pi",
)
def test_real_pi_calls_kg_and_reads_the_returned_evidence(tmp_path):
    pytest.importorskip("alphaapollo.domains.bio.tools.knowledge_graph")
    pytest.importorskip("mcp")
    from alphaapollo.domains.bio.tools.knowledge_graph import make_kg_executor
    from alphaapollo.domains.bio.tools.mcp import bio_external_bridge

    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.pi.agent import PiAgent

    config = provider_config(tmp_path)
    startup_timeout = int(os.environ.get("ALPHADIANA_KG_STARTUP_TIMEOUT_S", "15"))
    candidates = list(config["candidate_nodes"])
    path = tmp_path / "provider.json"
    path.write_text(json.dumps(config))
    expected_path = os.environ.get("ALPHADIANA_KG_EXPECTED_RESULT")
    if expected_path:
        # A captured direct-call result avoids a second full database admission
        # in a low-memory VM; actual MCP evidence must still match it exactly.
        expected = json.loads(Path(expected_path).read_text())
        assert expected["snapshot_digest"] == config["snapshot"]["sha256"]
    else:
        executor = make_kg_executor(config)
        try:
            from alphaapollo.domains.bio.tools.knowledge_graph import (
                KnowledgeGraphQueryInput,
            )

            expected = executor._knowledge_graph.query(
                KnowledgeGraphQueryInput(
                    candidate_ids=candidates, max_hops=2, max_edges=100
                )
            )
        finally:
            executor.close()
    requests, observed = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            results = [m for m in request["messages"] if m.get("role") == "tool"]
            message = {"role": "assistant"}
            if not results:
                message.update(
                    content=None,
                    tool_calls=[
                        {
                            "id": "kg-call",
                            "index": 0,
                            "type": "function",
                            "function": {
                                "name": "bio_kg_query",
                                "arguments": json.dumps(
                                    {
                                        "candidate_ids": candidates,
                                        "max_hops": 2,
                                        "max_edges": 100,
                                    }
                                ),
                            },
                        }
                    ],
                )
                finish = "tool_calls"
            else:
                content = results[-1]["content"]
                if isinstance(content, list):
                    content = "\n".join(b.get("text", "") for b in content)
                payload = json.loads(content)
                if "stdout" in payload:
                    payload = json.loads(payload["stdout"])
                evidence = payload["result"]
                observed.append(evidence)
                message["content"] = json.dumps(
                    {
                        "snapshot_digest": evidence["snapshot_digest"],
                        "binding_digest": evidence["binding_digest"],
                        "edge_count": len(evidence["edges"]),
                    }
                )
                finish = "stop"
            chunks = [
                {
                    "id": "kg-fixture",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": request["model"],
                    "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 10,
                        "total_tokens": 20,
                    }
                    if reason
                    else None,
                }
                for delta, reason in ((message, None), ({}, finish))
            ]
            data = (
                "".join("data: " + json.dumps(c) + "\n\n" for c in chunks)
                + "data: [DONE]\n\n"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    agent = PiAgent()
    (tmp_path / "process-root").mkdir(mode=0o700)
    try:
        bridge = bio_external_bridge(
            factory="alphaapollo.domains.bio.tools.knowledge_graph:make_kg_executor",
            config=path,
            tool_ids=["bio_kg_query"],
            max_tool_calls=1,
        )
        bridge["args"] += ["--session-id", "{task_session_id}"]
        database_tmpdir = os.environ.get("ALPHADIANA_KG_DATABASE_TMPDIR")
        if database_tmpdir:
            bridge["env"] = {"TMPDIR": database_tmpdir}
        agent.setup(
            {
                "runtime": "process",
                "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
                "process_root": str(tmp_path / "process-root"),
                "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                "api_key": "keyless",
                "model": "fixture",
                "timeout": max(60, startup_timeout + 45),
                "max_tokens": 1024,
                "max_turns": 2,
                "tool_session": tool_session_config(
                    bridge, path, config, startup_timeout
                ),
            }
        )
        response = agent.solve(
            BenchmarkTask(
                task_id="kg-transport",
                problem="Query the granted KG tool, then report snapshot_digest, binding_digest and edge_count from its result.",
                ground_truth=None,
                metadata={"mcp_tool_grants": ["bio_kg_query"]},
            )
        )
    finally:
        agent.teardown()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert len(requests) == 2
    assert observed == [expected]
    assert json.loads(response.answer) == {
        "snapshot_digest": expected["snapshot_digest"],
        "binding_digest": expected["binding_digest"],
        "edge_count": len(expected["edges"]),
    }
    receipt = response.metadata["mcp_tool_session"]
    assert receipt["actual_calls"] == receipt["successful_calls"] == 1
    assert receipt["calls"][0]["name"] == "bio_kg_query"
    assert receipt["status"] == "closed"
