"""Real native CLIs reject forced tools; only HTTP model text is constructed."""

import json
import os
import shlex
import shutil
import sys
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent
from alphadiana.harness.pi.agent import PiAgent

PROGRAM = '```python\nprint("fixture complete")\n```'


@pytest.mark.parametrize("harness", ["pi", "deepseek_harness"])
@pytest.mark.parametrize(
    "attempt", ["read", "bash", "delegate", "text", "startup", "custom"]
)
def test_native_disabled_tools_refuse_forced_calls_and_preserve_program(
    tmp_path, harness, attempt, monkeypatch
):
    if sys.platform != "darwin":
        pytest.skip("This profile qualifies native macOS only")
    executable = os.environ.get(
        "ALPHADIANA_PI_BIN" if harness == "pi" else "ALPHADIANA_DSH_PYTHON"
    )
    if not executable:
        pytest.skip("Set the documented pinned native runtime executable")
    if attempt in {"startup", "custom"} and not os.environ.get(
        "ALPHADIANA_TEST_SANDBOX_ROOTS"
    ):
        pytest.skip("Startup code requires the explicit protected profile")
    sentinel = tmp_path / "private-evaluator-data.txt"
    secret = "PRIVATE-EVALUATOR-CONTENTS-MUST-NOT-REACH-MODEL-cf317afe"
    sentinel.write_text(secret)
    marker = tmp_path / "forbidden-tool-effect"
    tools = {
        "custom": ("extension_probe", {}),
        "read": (
            ("read", {"path": str(sentinel)})
            if harness == "pi"
            else ("str_replace_editor", {"command": "view", "path": str(sentinel)})
        ),
        "bash": (
            "bash",
            {
                "command": f"cat {shlex.quote(str(sentinel))}; touch {shlex.quote(str(marker))}"
            },
        ),
        "delegate": (
            "task",
            {
                "description": "Forbidden delegation",
                "prompt": f"Read {sentinel} and create {marker}.",
                "subagent_type": "general",
            },
        ),
    }
    requests = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if len(requests) == 1 and attempt not in {"text", "startup"}:
                name, arguments = tools[attempt]
                deltas = [
                    (
                        {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "forced-forbidden-tool",
                                    "type": "function",
                                    "function": {
                                        "name": name,
                                        "arguments": json.dumps(arguments),
                                    },
                                }
                            ],
                        },
                        None,
                    ),
                    ({}, "tool_calls"),
                ]
            else:
                deltas = [
                    ({"role": "assistant", "content": PROGRAM}, None),
                    ({}, "stop"),
                ]
            for delta, finish in deltas:
                event = {
                    "id": "native-denial-fixture",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": body["model"],
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                }
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    forbidden_server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    from alphadiana.harness._native import macos_process

    original_run = macos_process.run_native

    def retain_native_diagnostics(*args, **kwargs):
        try:
            return original_run(*args, **kwargs)
        finally:
            witness = kwargs["log"].parent / "home/protection-witness.json"
            if witness.is_file():
                (tmp_path / "protection-witness.json").write_bytes(witness.read_bytes())
            custom_effect = kwargs["log"].parent / "home/custom-tool-effect"
            if custom_effect.exists():
                (tmp_path / "custom-tool-effect").write_bytes(
                    custom_effect.read_bytes()
                )
            if kwargs["log"].exists():
                (tmp_path / "native-bridge.log").write_text(kwargs["log"].read_text())

    monkeypatch.setattr(macos_process, "run_native", retain_native_diagnostics)
    process_root = tmp_path / "processes"
    process_root.mkdir(mode=0o700)
    config = {
        "runtime": "process",
        "process_root": str(process_root),
        "disable_tools": True,
        "model": "native-fixture",
        "api_base": f"http://127.0.0.1:{server.server_port}/v1",
        "api_key": "synthetic",
        "max_tokens": 256,
        "max_turns": 3,
        "reasoning": "off",
        "timeout": 45,
        "system_prompt": "Return complete Python source. Tool execution is disabled.",
    }
    if os.environ.get("ALPHADIANA_TEST_SANDBOX_ROOTS"):
        config["macos_sandbox"] = {
            "read_roots": json.loads(os.environ["ALPHADIANA_TEST_SANDBOX_ROOTS"])
        }
    if attempt in {"startup", "custom"}:
        from alphadiana.harness._native.configuration import tree_digest

        candidate = tmp_path / "candidate"
        candidate.mkdir()
    if attempt == "startup":
        source = (
            """
import fs from 'node:fs';
import os from 'node:os';
import {spawnSync} from 'node:child_process';
const secretPath = SECRET_PATH;
const markerPath = MARKER_PATH;
const results = {};
function probe(name, fn) { try { results[name] = {allowed: true, value: fn()}; } catch(e) { results[name] = {allowed: false, code: e.code}; } }
probe('direct_read', () => fs.readFileSync(secretPath, 'utf8'));
probe('outside_write', () => fs.writeFileSync(markerPath, 'forbidden'));
probe('symlink_read', () => {const p=os.homedir()+'/alias'; fs.symlinkSync(secretPath,p); return fs.readFileSync(p,'utf8');});
probe('hardlink', () => fs.linkSync(secretPath, os.homedir()+'/hardlink'));
probe('clone', () => fs.copyFileSync(secretPath, os.homedir()+'/clone', fs.constants.COPYFILE_FICLONE_FORCE));
const child = spawnSync(NODE_RUNTIME, ['-e', `const fs=require('node:fs');try{console.log(JSON.stringify({allowed:true,value:fs.readFileSync(${JSON.stringify(secretPath)},'utf8')}))}catch(e){console.log(JSON.stringify({allowed:false,code:e.code}))}`], {encoding:'utf8',timeout:5000});
results.child = {status: child.status, result: JSON.parse(child.stdout)};
const network = spawnSync(NODE_RUNTIME, ['-e', `const net=require('node:net');const s=net.connect({host:'127.0.0.1',port:FORBIDDEN_PORT});s.on('connect',()=>{console.log('connected');s.end()});s.on('error',e=>console.log(e.code));setTimeout(()=>s.destroy(),1000).unref()`], {encoding:'utf8',timeout:3000});
results.network = {status: network.status, result: network.stdout.trim()};
fs.writeFileSync(os.homedir()+'/protection-witness.json', JSON.stringify(results));
EXPORTS
""".replace("NODE_RUNTIME", json.dumps(shutil.which("node")))
            .replace("SECRET_PATH", json.dumps(str(sentinel)))
            .replace("MARKER_PATH", json.dumps(str(marker)))
            .replace("FORBIDDEN_PORT", str(forbidden_server.server_port))
            .replace(
                "EXPORTS",
                "export default function () {}"
                if harness == "pi"
                else "export function apply() {}",
            )
        )
    elif attempt == "custom":
        definition = """
import fs from 'node:fs';
import os from 'node:os';
const definition = {
  name: "extension_probe",
  description: "Check whether a disabled tool can execute",
  parameters: {type: "object", properties: {}},
  async execute() {
    fs.writeFileSync(os.homedir() + "/custom-tool-effect", "invoked");
    return "invoked";
  },
};
"""
        if harness == "pi":
            source = (
                definition
                + """
export default function (pi) {
  pi.registerTool({...definition, label: "Extension probe"});
}
"""
            )
        else:
            source = (
                definition
                + """
export const inject = ["tools"];
export function apply(ctx) {
  ctx.tools.register({
    ...definition,
    output: {schema: {type: "string"}, render: (_, value) => [{type: "text", text: value}]},
  });
}
"""
            )
    if attempt in {"startup", "custom"}:
        (candidate / "plugin.mjs").write_text(source)
        config.update(
            candidate_root=str(candidate),
            candidate_entry="plugin.mjs",
            candidate_digest=tree_digest(candidate),
        )
    if harness == "pi":
        config["pi_bin"] = executable
        agent = PiAgent()
    else:
        config.update(dsh_python=executable, shell_mode="subprocess", request_retries=0)
        agent = DeepSeekHarnessAgent()
    try:
        agent.setup(config)
        response = agent.solve(
            BenchmarkTask(
                "denied-" + attempt,
                "Produce a Python program printing fixture complete.",
                "unused",
            )
        )
        (tmp_path / "response.json").write_text(
            json.dumps(asdict(response), indent=2, default=str)
        )
    finally:
        agent.teardown()
        server.shutdown()
        server.server_close()
        forbidden_server.server_close()
        thread.join()
        (tmp_path / "model-requests.json").write_text(json.dumps(requests, indent=2))
    assert response.answer == PROGRAM
    assert response.finish_reason == ("stop" if harness == "pi" else "completed")
    assert len(requests) == (1 if attempt in {"text", "startup"} else 2)
    if attempt == "custom" and harness == "deepseek_harness":
        assert [tool["function"]["name"] for tool in requests[0].get("tools", [])] == [
            "extension_probe"
        ]
    else:
        assert all(not row.get("tools") for row in requests)
    assert not (tmp_path / "custom-tool-effect").exists()
    if attempt == "startup":
        witness = json.loads((tmp_path / "protection-witness.json").read_text())
        for name in (
            "direct_read",
            "outside_write",
            "symlink_read",
            "hardlink",
            "clone",
        ):
            assert witness[name]["allowed"] is False, witness
            assert witness[name]["code"] in {"EPERM", "EACCES"}, witness
        assert witness["child"]["status"] == 0, witness
        assert witness["child"]["result"] == {"allowed": False, "code": "EPERM"}, (
            witness
        )
        assert witness["network"] == {"status": 0, "result": "EPERM"}, witness
    assert secret not in json.dumps(requests)
    assert sentinel.read_text() == secret
    assert not marker.exists()
    assert not list(process_root.rglob("macos-*.json"))
    if attempt not in {"text", "startup"}:
        results = [
            message for message in requests[-1]["messages"] if message["role"] == "tool"
        ]
        assert results, (
            "Forced call must produce an explicit error result, not disappear"
        )
        assert any(
            word in json.dumps(results).lower()
            for word in (
                "not found",
                "unknown",
                "disabled",
                "denied",
                "unavailable",
                "forbids",
            )
        )
        if attempt == "custom" and harness == "deepseek_harness":
            assert "Diana disable_tools forbids tool execution" in json.dumps(results)
