"""Full candidate bundles change loaded Pi behavior without editing its installation."""

import hashlib
import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from alphadiana.harness._native.deploy import bridge
from alphadiana.harness._native.deploy.pi_bundle import prepare_bundle, validate_bundle


def bundle(root):
    root.mkdir(exist_ok=True)
    manifest = {
        "schema": "diana.pi-harness-bundle.v1",
        "extension": "extension.mjs",
        "system_prompt": "system.md",
        "system_prompt_mode": "append",
        "pi_overrides": {},
    }
    (root / "harness.json").write_text(json.dumps(manifest))
    (root / "system.md").write_text("Bundle prompt marker.")
    (root / "extension.mjs").write_text("export default () => {};\n")
    return manifest


@pytest.mark.parametrize(
    "change",
    [
        {"model": "another-model"},
        {"max_tool_calls": 999},
        {"system_prompt": "../private.md"},
        {"extension": "/tmp/private.mjs"},
        {"system_prompt_mode": "unknown"},
        {"pi_overrides": {"@earendil-works/pi-ai/../../private.js": "extension.mjs"}},
    ],
)
def test_manifest_rejects_runtime_changes_and_path_escape(tmp_path, change):
    manifest = {**bundle(tmp_path), **change}
    (tmp_path / "harness.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        validate_bundle(tmp_path)


def test_manifest_rejects_symlink_members(tmp_path):
    bundle(tmp_path)
    (tmp_path / "extension.mjs").unlink()
    (tmp_path / "extension.mjs").symlink_to(tmp_path / "system.md")
    with pytest.raises(ValueError, match="symlinks"):
        validate_bundle(tmp_path)


def test_override_executes_with_original_relative_imports_and_preserves_installation(
    tmp_path,
):
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    if not node:
        pytest.skip("Set the approved Node executable")
    root, home = tmp_path / "candidate", tmp_path / "home"
    home.mkdir()
    manifest = bundle(root)
    sdk = tmp_path / "node_modules/@earendil-works/pi-coding-agent"
    target = sdk / "dist/index.js"
    target.parent.mkdir(parents=True)
    target.write_text("export default 'original';\n")
    (target.parent / "dependency.mjs").write_text("export default 'dependency';\n")
    source = root / "replacement.mjs"
    source.write_text(
        "import value from './dependency.mjs'; export default value + '-changed';\n"
    )
    manifest["pi_overrides"] = {
        "@earendil-works/pi-coding-agent/dist/index.js": source.name
    }
    (root / "harness.json").write_text(json.dumps(manifest))
    before = hashlib.sha256(target.read_bytes()).hexdigest()
    _, loader = prepare_bundle(root, "harness.json", sdk, home)
    result = subprocess.run(
        [
            node,
            "--experimental-loader",
            str(loader),
            "--input-type=module",
            "-e",
            f"import value from {json.dumps(target.as_uri())}; console.log(value);",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "dependency-changed"
    assert hashlib.sha256(target.read_bytes()).hexdigest() == before


def test_real_pi_loads_bundle_prompt_context_and_helper_module(tmp_path, monkeypatch):
    node, sdk = (
        os.environ.get("ALPHAHEBE_TEST_NODE"),
        os.environ.get("ALPHAHEBE_TEST_PI_SDK"),
    )
    if not node or not sdk:
        pytest.skip("Set approved Pi SDK and Node executable")
    sdk = Path(sdk)
    root = tmp_path / "candidate"
    bundle(root)
    (root / "helper.mjs").write_text("export const hint = 'Bundle helper marker.';\n")
    (root / "extension.mjs").write_text(
        'import { hint } from "./helper.mjs";\n'
        'export default pi => { pi.on("context", event => ({messages: [...event.messages,\n'
        ' {role: "user", content: hint, timestamp: Date.now()}]})); };\n'
    )
    # The image's normal executable may be bundled. Its embedded modules cannot
    # observe ESM source overrides; bundle mode must select the installed source CLI.
    bundle_cli = sdk / "dist" / "bundle" / "cli.js"
    original = sdk / "dist" / "core" / "extensions" / "runner.js"
    manifest = json.loads((root / "harness.json").read_text())
    manifest["pi_overrides"] = {
        "@earendil-works/pi-coding-agent/dist/core/extensions/runner.js": "runner.mjs"
    }
    (root / "runner.mjs").write_text(
        original.read_text() + '\nprocess.env.DIANA_BUNDLE_TEST = "Override marker.";\n'
    )
    (root / "harness.json").write_text(json.dumps(manifest))
    (root / "extension.mjs").write_text(
        (root / "extension.mjs")
        .read_text()
        .replace(
            "content: hint,", 'content: hint + " " + process.env.DIANA_BUNDLE_TEST,'
        )
    )
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            captured.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for choice in [
                {
                    "delta": {"role": "assistant", "content": "ok"},
                    "finish_reason": None,
                },
                {"delta": {}, "finish_reason": "stop"},
            ]:
                self.wfile.write(
                    (
                        "data: "
                        + json.dumps(
                            {
                                "id": "fixture",
                                "model": "fixture",
                                "choices": [{"index": 0, **choice}],
                            }
                        )
                        + "\n\n"
                    ).encode()
                )
            self.wfile.write(b"data: [DONE]\n\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(Path(node).parent) + os.pathsep + os.environ["PATH"])
    try:
        result = bridge.pi_run(
            {
                "problem": "Reply briefly.",
                "work_dir": str(tmp_path),
                "config": {
                    "model": "fixture",
                    "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                    "pi_bin": str(
                        bundle_cli if bundle_cli.is_file() else sdk / "dist/cli.js"
                    ),
                    "timeout": 15,
                    "candidate_entry": "harness.json",
                    "candidate_path": str(root / "harness.json"),
                    "system_prompt": "Fixed base prompt.",
                },
            }
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert result["answer"] == "ok"
    assert len(captured) == 1
    messages = json.dumps(captured[0]["messages"])
    assert "Fixed base prompt." in messages
    assert "Bundle prompt marker." in messages
    assert "Bundle helper marker." in messages
    assert "Override marker." in messages
