"""Local provider transport fixtures; no external model service is used."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def receiver():
    state = {
        "calls": [],
        "delay": 0,
        "error": False,
        "entered": threading.Event(),
        "empty_usage_choice": False,
        "late_text": False,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["calls"].append(request)
            state["entered"].set()
            if state["error"]:
                if state.get("gateway_headers"):
                    self.send_response(503)
                    for name, value in state["gateway_headers"].items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"local failure"}}')
                else:
                    self.send_error(503)
                return
            self.send_response(200)
            for name, value in state.get("gateway_headers", {}).items():
                self.send_header(name, value)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunks = [
                {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": state.get("first_text", "Hello ")},
                            "finish_reason": None,
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": "world"},
                            "finish_reason": None,
                        }
                    ]
                },
                {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 5,
                        "completion_tokens": 2,
                        "total_tokens": 7,
                    },
                },
            ]
            if "reply" in state:
                chunks[0]["choices"][0]["delta"]["content"] = state["reply"]
                chunks[1]["choices"][0]["delta"]["content"] = ""
            if "responses" in state:
                reply = state["responses"][len(state["calls"]) - 1]
                chunks[0]["choices"][0]["delta"] = (
                    {
                        "tool_calls": [
                            {"index": i, **call} for i, call in enumerate(reply)
                        ]
                    }
                    if isinstance(reply, list)
                    else {"content": reply}
                )
                chunks[1]["choices"][0]["delta"] = {}
                chunks[2]["choices"][0]["finish_reason"] = (
                    "tool_calls" if isinstance(reply, list) else "stop"
                )
            if state.get("empty_usage_choice"):
                chunks[-1]["choices"] = [
                    {"index": 0, "delta": {}, "finish_reason": None}
                ]
            if state.get("late_text"):
                chunks[-1]["choices"] = [
                    {"index": 0, "delta": {"content": "late"}, "finish_reason": None}
                ]
            try:
                for item in chunks:
                    self.wfile.write(
                        (
                            "data: "
                            + json.dumps(
                                {
                                    "id": "physical-1",
                                    "model": "fixture",
                                    "object": "chat.completion.chunk",
                                    "created": 1,
                                    **item,
                                }
                            )
                            + "\n\n"
                        ).encode()
                    )
                    self.wfile.flush()
                    time.sleep(state["delay"])
                self.wfile.write(b"data: [DONE]\n\n")
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1", state
    server.shutdown()
    server.server_close()
    thread.join()
