"""Serving observations retain failures and use tokens rather than SSE chunk counts."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from scripts.validation.serving_workload.metrics import jain, percentile, summarize
from scripts.validation.serving_workload.protocol import validate
from scripts.validation.serving_workload.transport import request


def test_failed_streams_do_not_improve_success_percentiles_or_throughput():
    records = [
        {
            "outcome": "completed",
            "tenant": "a",
            "replica": "one",
            "completion_tokens": 8,
            "ttft_seconds": 1,
            "tpot_seconds": 0.1,
            "end_to_end_seconds": 2,
        },
        {
            "outcome": "completed",
            "tenant": "b",
            "replica": "two",
            "completion_tokens": 8,
            "ttft_seconds": 3,
            "tpot_seconds": 0.2,
            "end_to_end_seconds": 5,
        },
        {"outcome": "partial_stream", "tenant": "a", "end_to_end_seconds": 0.01},
    ]
    summary = summarize(
        records,
        10,
        {"ttft_seconds": 2, "tpot_seconds": 0.15, "end_to_end_seconds": 4},
        ["a", "b"],
    )
    assert summary["requests_per_second"] == 0.2
    assert summary["slo_qualified_requests_per_second"] == 0.1
    assert summary["ttft_p95_seconds"] == 3
    assert summary["completion_jain_index"] == 1
    assert summary["outcomes"]["partial_stream"] == 1
    assert percentile([]) is None
    assert jain([0, 0]) is None
    assert jain([1, 0]) == 0.5


class FixtureStream(httpx.AsyncByteStream):
    def __init__(self, events, *, fail=False):
        self.events = events
        self.fail = fail

    async def __aiter__(self):
        for event in self.events:
            await asyncio.sleep(0.001)
            yield ("data: " + json.dumps(event) + "\n\n").encode()
        if self.fail:
            raise httpx.ReadError("interrupted fixture")


def test_real_sse_parser_uses_usage_and_requires_terminal():
    async def run():
        rows = []
        chunks = [
            {
                "model": "tiny-cpu",
                "choices": [{"delta": {"content": "several tokens"}}],
            },
            {"model": "tiny-cpu", "choices": [{"delta": {"content": " last"}}]},
            {
                "model": "tiny-cpu",
                "choices": [{"delta": {}, "finish_reason": "length"}],
                "usage": {"completion_tokens": 8},
            },
        ]
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, stream=FixtureStream(chunks))
            )
        ) as client:
            result = await request(
                client,
                "http://fixture/v1",
                "a",
                "one",
                {"model": "tiny-cpu", "max_tokens": 8},
                records=rows,
            )
        assert rows == [result]
        assert result["outcome"] == "completed"
        assert result["completion_tokens"] == 8
        assert result["tpot_seconds"] == pytest.approx(
            (result["events"][1]["seconds"] - result["events"][0]["seconds"]) / 7
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, stream=FixtureStream(chunks[:1], fail=True)
                )
            )
        ) as client:
            failed = await request(
                client,
                "http://fixture/v1",
                "a",
                "two",
                {"model": "tiny-cpu", "max_tokens": 8},
            )
        assert failed["outcome"] == "partial_stream"
        assert "completion_tokens" not in failed

    asyncio.run(run())


def test_cancelled_measurements_remain_in_the_receipt():
    async def run():
        rows = []
        event = {"choices": [{"delta": {"content": "first"}}]}
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, stream=FixtureStream([event]))
            )
        ) as client:
            result = await request(
                client,
                "http://fixture/v1",
                "a",
                "one",
                {"model": "tiny-cpu", "max_tokens": 8},
                cancel=True,
                records=rows,
            )
        assert rows[0]["outcome"] == "client_cancelled"
        assert result["end_to_end_seconds"] > 0

    asyncio.run(run())


def test_budget_dispatch_cap_includes_readiness_requests():
    pytest.importorskip("alphacore_serving")
    from scripts.validation.serving_workload.runner import Budget

    async def run():
        budget = Budget({"model_requests": 2, "requested_output_tokens": 9})
        for cap in (1, 8):
            await budget.before_dispatch(
                httpx.Request(
                    "POST",
                    "http://engine/v1/chat/completions",
                    json={"max_tokens": cap},
                )
            )
        with pytest.raises(RuntimeError, match="budget"):
            await budget.before_dispatch(
                httpx.Request(
                    "POST", "http://engine/v1/chat/completions", json={"max_tokens": 1}
                )
            )
        assert len(budget.events) == 2
        assert budget.tokens == 9

    asyncio.run(run())


def test_protocol_refuses_port_collision_and_unbounded_retries(tmp_path):
    protocol = json.loads(
        (
            Path(__file__).parents[3] / "configs/validation/serving_workload_mac.json"
        ).read_text()
    )
    deployment = {"gateway_port": 19160, "engine_ports": [19161, 19161]}
    with pytest.raises(ValueError, match="ports"):
        validate(protocol, deployment)
    protocol["connect_retries"] = 1
    with pytest.raises(ValueError, match="retries"):
        validate(protocol, deployment)


def test_protocol_rejects_any_changed_recipe_control():
    protocol = json.loads(
        (
            Path(__file__).parents[3] / "configs/validation/serving_workload_mac.json"
        ).read_text()
    )
    protocol["autoscaling"]["maximum"] = 500
    with pytest.raises(ValueError, match="recipe"):
        validate(protocol, {})


def test_manifest_seal_is_checked_before_runtime_loading(tmp_path):
    from scripts.validation.serving_workload.protocol import verify

    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "manifest.sha256").write_text("0" * 64)
    with pytest.raises(ValueError, match="seal"):
        verify(tmp_path)


def test_resource_sampler_retains_bad_receipt_without_stopping(tmp_path):
    pytest.importorskip("alphacore_serving")
    from types import SimpleNamespace
    from scripts.validation.serving_workload.observer import sample

    (tmp_path / "status.json").write_text("not JSON")

    async def run():
        stop = asyncio.Event()
        rows = []
        task = asyncio.create_task(
            sample(
                SimpleNamespace(snapshot=lambda: {}),
                [SimpleNamespace(directory=tmp_path)],
                stop,
                rows,
                0.001,
            )
        )
        await asyncio.sleep(0.01)
        stop.set()
        await task
        assert rows and rows[0]["errors"]
        assert rows[0]["processes"][0]["role"] == "gateway-controller"

    asyncio.run(run())


def test_measured_pool_keeps_legacy_calls_and_forwards_affinity(monkeypatch):
    pytest.importorskip("alphacore_serving")
    from types import SimpleNamespace

    from alphacore_serving.pool import Pool, Tenant

    from scripts.validation.serving_workload.observer import MeasuredPool

    pool = MeasuredPool({"tenant": Tenant()})
    pool.observations = []
    replica = SimpleNamespace(name="replica")
    calls = []

    async def legacy(_pool, tenant, identity, deadline, excluded):
        calls.append((tenant, identity, deadline, excluded))
        return replica

    async def current(_pool, tenant, identity, deadline, excluded, affinity):
        calls.append((tenant, identity, deadline, excluded, affinity))
        return replica

    args = ("tenant", object(), 100, frozenset({"unavailable"}))
    monkeypatch.setattr(Pool, "acquire", legacy)
    assert asyncio.run(pool.acquire(*args)) is replica
    monkeypatch.setattr(Pool, "acquire", current)
    assert asyncio.run(pool.acquire(*args, "route")) is replica

    assert calls == [args, (*args, "route")]
    assert [entry["outcome"] for entry in pool.observations] == ["granted", "granted"]


@pytest.mark.parametrize("cancel_during_scale", [False, True])
def test_full_orchestrator_with_real_owned_fixture_servers(
    tmp_path, monkeypatch, cancel_during_scale
):
    """Exercise real HTTP, journals, subprocesses and every phase without model calls."""
    pytest.importorskip("alphacore_serving")
    import socket
    import sys
    from scripts.validation.serving_workload import runner

    script = tmp_path / "fixture.py"
    script.write_text("""import json,sys,time
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def do_GET(self):
  self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"data":[{"id":"fixture/tiny-llama@qualification"}]}).encode())
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
  self.send_response(200); self.send_header("Content-Type","text/event-stream" if body.get("stream") else "application/json");self.end_headers()
  if not body.get("stream"):
   self.wfile.write(json.dumps({"model":body["model"]}).encode());return
  try:
   for content in ("one", " two"):
    self.wfile.write(("data: "+json.dumps({"model":body["model"],"choices":[{"delta":{"content":content}}]})+"\\n\\n").encode());self.wfile.flush();time.sleep(.03)
   self.wfile.write(("data: "+json.dumps({"model":body["model"],"choices":[{"delta":{},"finish_reason":"length"}],"usage":{"completion_tokens":body["max_tokens"]}})+"\\n\\n").encode())
  except (BrokenPipeError,ConnectionResetError): pass
ThreadingHTTPServer(("127.0.0.1",int(sys.argv[1])),Handler).serve_forever()
""")
    sockets = [socket.socket() for _ in range(3)]
    for sock in sockets:
        sock.bind(("127.0.0.1", 0))
    ports = [sock.getsockname()[1] for sock in sockets]
    for sock in sockets:
        sock.close()
    protocol = json.loads(
        (
            Path(__file__).parents[3] / "configs/validation/serving_workload_mac.json"
        ).read_text()
    )
    deployment = {
        "gateway_port": ports[0],
        "engine_ports": ports[1:],
        "engine_model": "fixture/tiny-llama@qualification",
        "weights_sha256": "fixture",
        "runtime_identity": "fixture",
        "hub_cache": str(tmp_path),
        "engine_executable": sys.executable,
    }
    original_resource = runner.SupervisedProcessResource

    class DelayedResource(original_resource):
        async def allocate(self):
            await asyncio.sleep(10)
            await super().allocate()

    def fixture_resource(directory, argv, **kwargs):
        port = argv[argv.index("--port") + 1]
        resource_type = (
            DelayedResource
            if cancel_during_scale and int(port) == ports[2]
            else original_resource
        )
        return resource_type(directory, [sys.executable, str(script), port], **kwargs)

    monkeypatch.setattr(runner, "SupervisedProcessResource", fixture_resource)
    experiment = runner.Experiment(
        {"protocol": protocol, "deployment": deployment}, tmp_path
    )
    if cancel_during_scale:
        protocol["fixed_phases"] = []

        async def run_cancelled():
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(experiment.run(), 0.6)
            assert experiment.phases[0]["cleanup"] == "complete"
            assert "CancelledError" in experiment.phases[0]["autoscaler_error"]
            assert not experiment.phases[0]["final_pool"]["replicas"]
            assert not [
                task
                for task in asyncio.all_tasks()
                if task is not asyncio.current_task() and not task.done()
            ]

        asyncio.run(run_cancelled())
        return
    asyncio.run(asyncio.wait_for(experiment.run(), 30))
    assert len(experiment.phases) == 9
    assert all(p["cleanup"] == "complete" for p in experiment.phases)
    for phase in experiment.phases[:5]:
        assert phase["summary"]["outcomes"] == {"completed": 24}
    assert experiment.phases[-1]["active_at_drain"] == 1
    assert experiment.phases[-2]["records"][0]["outcome"] == "client_cancelled"
    assert experiment.phases[-4]["summary"]["outcomes"]["http_error"] > 0
    assert experiment.phases[-3]["summary"]["outcomes"].get("completed", 0) == 0
    assert all(not p["final_pool"]["replicas"] for p in experiment.phases)
