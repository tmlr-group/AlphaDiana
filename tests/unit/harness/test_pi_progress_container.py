"""Opt-in real rootless transport with constructed responses, never a model."""

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from alphadiana.harness._native.deploy.pi_progress import PREFIX


def progress_rows(path):
    pending = b""
    rows = []
    for line in path.read_bytes().splitlines():
        parts = line.split(b" ", 3)
        if len(parts) != 4 or parts[1] != b"stderr":
            continue
        pending += parts[3]
        if parts[2] == b"F":
            text = pending.decode()
            if text.startswith(PREFIX):
                rows.append(json.loads(text[len(PREFIX) :]))
            pending = b""
    return rows


def test_live_rootless_spool_and_canonical_packet(tmp_path):
    image = os.environ.get("ALPHADIANA_TEST_PI_PROGRESS_IMAGE")
    if not image:
        pytest.skip(
            "Explicit isolated progress image required; no pulls or model calls"
        )
    from alphacore.execution.container_runtime.podman_cli import PodmanCLI

    from alphadiana.harness._native.delivery import read_native_spool

    runtime = PodmanCLI()
    assert runtime.rootless() and runtime.image_exists(image)
    release = threading.Event()
    requests = []
    source = "```cpp\nint main() {return 0;}\n```"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            first = len(requests) == 1
            if not first and not release.wait(20):
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            delta = {"role": "assistant", "reasoning_content": "fixture reasoning"}
            finish = "stop"
            if first:
                delta["tool_calls"] = [
                    {
                        "index": 0,
                        "id": "probe-1",
                        "type": "function",
                        "function": {
                            "name": "bash",
                            "arguments": json.dumps(
                                {"command": "printf progress-tool-ok"}
                            ),
                        },
                    }
                ]
                finish = "tool_calls"
            else:
                delta["content"] = source
            for value, stop in ((delta, None), ({}, finish)):
                packet = {
                    "id": "fixture",
                    "object": "chat.completion.chunk",
                    "model": "fixture",
                    "choices": [{"index": 0, "delta": value, "finish_reason": stop}],
                }
                self.wfile.write(("data: " + json.dumps(packet) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    execution = uuid.uuid4().hex
    name = "diana-observation-test-" + execution
    log = tmp_path / "native.log"
    log.touch(mode=0o600)
    results, errors = [], []
    thread = None
    try:
        runtime.create(
            image,
            name=name,
            remove=False,
            command=["/opt/runtime/bin/python", "/opt/bridge.py"],
            user="1000:1000",
            workdir="/work",
            network=runtime.host_loopback_network(timeout=10),
            env={"HOME": "/tmp/home", "PYTHONDONTWRITEBYTECODE": "1"},
            extra_args=[
                "--pull=never",
                "--http-proxy=false",
                "--interactive",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--tmpfs=/tmp:rw,mode=1777",
                "--tmpfs=/work:rw,mode=1777",
                "--log-driver=k8s-file",
                "--log-opt",
                f"path={log}",
                "--label",
                f"alphadiana.execution={execution}",
            ],
            timeout=15,
        )
        payload = {
            "harness": "pi",
            "problem": "Run the supplied fixture tool and deliver code.",
            "config": {
                "model": "fixture",
                "api_base": f"http://10.0.2.2:{server.server_port}/v1",
                "timeout": 25,
                "max_turns": 4,
                "reasoning": "high",
                "progress_logging": True,
            },
        }

        def execute():
            try:
                results.append(
                    runtime.start_attached(
                        name, input_text=json.dumps(payload), timeout=35
                    )
                )
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=execute)
        thread.start()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            kinds = [row["kind"] for row in progress_rows(log)]
            if "thinking" in kinds and "tool_execution_end" in kinds:
                break
            if errors:
                raise errors[0]
            time.sleep(0.05)
        else:
            pytest.fail("Thinking/tool progress was not written before completion")
        assert thread.is_alive() and not results
        release.set()
        thread.join(25)
        assert not thread.is_alive() and not errors
        packet = json.loads(results[0].stdout)
        assert packet["answer"] == source and packet["finish_reason"] == "stop"
        assert json.loads(read_native_spool(log)) == packet
        kinds = [row["kind"] for row in progress_rows(log)]
        assert (
            "assistant_text" in kinds
            and "assistant_end" in kinds
            and "process_exit" in kinds
        )
        assert len(requests) == 2
        assert any(m.get("role") == "tool" for m in requests[-1]["messages"])
    finally:
        release.set()
        if thread is not None:
            thread.join(3)
        runtime.stop(name, stop_timeout=0, timeout=5, check=False)
        runtime.rm(name, force=True, ignore_missing=True, timeout=10)
        server.shutdown()
        server.server_close()
        serving.join(3)
