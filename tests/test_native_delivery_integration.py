"""Real native image and CLI; constructed provider and lost attach delivery."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.pi.agent import PiAgent


def test_real_host_fallback_without_resampling():
    image = os.environ.get("ALPHADIANA_SHARED_TEST_IMAGE")
    if not image:
        pytest.skip("An installed native image is required; no downloads")
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            requests.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, finish in [
                ({"role": "assistant", "content": "HOST_FALLBACK_OK"}, None),
                ({}, "stop"),
            ]:
                self.wfile.write(
                    (
                        "data: "
                        + json.dumps(
                            {
                                "id": "fixture",
                                "object": "chat.completion.chunk",
                                "model": "fixture",
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": delta,
                                        "finish_reason": finish,
                                    }
                                ],
                            }
                        )
                        + "\n\n"
                    ).encode()
                )
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    agent = PiAgent()
    host_loopback = os.environ.get("ALPHADIANA_TEST_HOST_LOOPBACK", "host.containers.internal")
    try:
        agent.setup(
            {
                "runtime": "podman",
                "image": image,
                "model": "fixture",
                "api_base": f"http://{host_loopback}:{server.server_port}/v1",
                "timeout": 30,
                "max_turns": 2,
            }
        )
        runner = agent.runtime._runner
        paths = []

        def lose_delivery(argv, **kwargs):
            if argv[1] == "create":
                path = Path(
                    next(
                        arg[5:]
                        for arg in argv
                        if arg.startswith("path=") and arg.endswith("native.log")
                    )
                )
                assert path.stat().st_mode & 0o777 == 0o600
                assert path.parent.stat().st_mode & 0o777 == 0o700
                paths.append(path)
            result = runner(argv, **kwargs)
            if argv[1:4] == ["start", "--attach", "--interactive"]:
                assert result.returncode == 0
                return subprocess.CompletedProcess(
                    argv, 0, result.stdout[:-10], result.stderr
                )
            return result

        agent.runtime._runner = lose_delivery
        result = agent.solve(BenchmarkTask("fixture", "Reply briefly.", ""))
        assert result.answer == "HOST_FALLBACK_OK"
        assert result.response_json["transport_delivery"]["resampled"] is False
        assert len(requests) == 1
        assert paths and not paths[0].exists(), (
            "Temporary protected log must be cleaned"
        )
    finally:
        agent.teardown()
        server.shutdown()
        server.server_close()
        thread.join()
