"""Unknown notification effects reconcile through an actual local HTTP receiver."""

import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from alphacore.callouts import CalloutTargets

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.review import ReviewWorkspace
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.delivery import WorkspaceDelivery


@pytest.fixture
def receiver():
    state = {"posts": [], "accepted": set(), "response": "close", "signatures": []}
    secret = "receiver-test-secret"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            assert hmac.compare_digest(
                self.headers["X-Diana-Signature"],
                hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(),
            )
            body = json.loads(raw)
            state["posts"].append(body)
            state["accepted"].add(body["delivery_id"])
            if state["response"] == "close":
                self.close_connection = True
                return
            self.send_response(int(state["response"]))
            self.end_headers()

        def do_GET(self):
            identity = self.path.rsplit("/", 1)[-1]
            assert hmac.compare_digest(
                self.headers["X-Diana-Signature"],
                hmac.new(
                    secret.encode(), ("receipt:" + identity).encode(), hashlib.sha256
                ).hexdigest(),
            )
            raw = json.dumps(
                {"delivery_id": identity, "accepted": identity in state["accepted"]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    targets = CalloutTargets(
        {
            "local": {
                "url": base + "/events",
                "receipt_url": base + "/receipts",
                "credential_ref": "LOCAL_RECEIVER_KEY",
            }
        },
        resolve_credential=lambda _: secret,
    )
    yield targets, state
    server.shutdown()
    server.server_close()
    thread.join()


def test_unknown_effect_reopens_and_reconciles_without_resending(tmp_path, receiver):
    targets, state = receiver
    store = ResultStore(str(tmp_path), "saved")
    store.append(
        BenchmarkTask("task", "Public", "PRIVATE-GOLD"),
        AgentResponse(answer="Public", raw_output="Output"),
        ScoreResult(False, 0, "PRIVATE-GOLD", "Public"),
    )
    source = ReviewWorkspace(tmp_path).observe(run_id="saved")["items"][0]["source"]
    workspace = WorkspaceDelivery(tmp_path, targets=targets)
    planned = workspace.plan_callout(
        destination="local", sources=[source], request_id="plan"
    )
    assert not state["posts"]
    configured_url = targets.targets["local"]["url"]
    targets.targets["local"]["url"] = configured_url + "/changed"
    with pytest.raises(ValueError, match="destination changed"):
        workspace.deliver(delivery_id=planned["id"], request_id="changed-target")
    assert not state["posts"]
    assert workspace.get_delivery(planned["id"])["attempts"] == 0
    targets.targets["local"]["url"] = configured_url
    delivered = workspace.deliver(delivery_id=planned["id"], request_id="deliver")
    assert delivered["status"] == "unknown" and len(state["posts"]) == 1
    workspace = WorkspaceDelivery(tmp_path, targets=targets)
    assert (
        workspace.deliver(delivery_id=planned["id"], request_id="deliver-again")[
            "status"
        ]
        == "unknown"
    )
    reconciled = workspace.reconcile_delivery(
        delivery_id=planned["id"], request_id="reconcile"
    )
    assert reconciled["status"] == "sent" and len(state["posts"]) == 1
    assert "PRIVATE-GOLD" not in json.dumps(state["posts"])
    assert state["posts"][0]["event"] == {"source_ids": [source]}
    assert targets.available() == [{"id": "local", "receipt_reconciliation": True}]


def test_non_2xx_and_preflight_failures_do_not_retry(receiver):
    targets, state = receiver
    state["response"] = "503"
    assert targets.send("local", "identity", {"source_ids": []})["status"] == "failed"
    assert len(state["posts"]) == 1
    with pytest.raises(ValueError, match="identities"):
        targets.send("local", "other", {"private_prompt": "sentinel"})
    targets.resolve_credential = lambda _: ""
    with pytest.raises(ValueError, match="credential"):
        targets.send("local", "other", {"source_ids": []})
    assert len(state["posts"]) == 1


def test_delivery_rejects_path_like_identity_before_touching_leases(tmp_path):
    workspace = WorkspaceDelivery(tmp_path, targets=CalloutTargets())
    with pytest.raises(FileNotFoundError):
        workspace.deliver(delivery_id="../../forged", request_id="forged")
    assert not (tmp_path / "forged.lock").exists()
