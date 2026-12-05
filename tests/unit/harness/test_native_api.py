"""Public native operations preserve the existing validation and ownership rules."""

import hashlib
import json
import os
import signal
import subprocess
import sys
from uuid import uuid4

import pytest

from alphadiana.harness import native


CONFIG = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture-v1",
    "api_base": "http://model.invalid/v1",
}


def test_public_port_import_does_not_load_runtimes():
    code = """
import importlib.abc
import sys

class Forbid(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith("alphadiana.harness._internal") or fullname.split(".")[0] in {
            "alphaapollo", "alphahebe", "httpx", "openai", "psutil"
        }:
            raise AssertionError("runtime imported: " + fullname)

sys.meta_path.insert(0, Forbid())
from alphadiana.harness import native
assert native.NATIVE_HARNESS_API_VERSION == 1
for name in native.__all__:
    getattr(native, name)
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "path", ["", "/absolute", "../entry.ts", "a/./entry", "a\\entry"]
)
def test_candidate_path_rejects_unsafe_inputs(path):
    with pytest.raises(ValueError, match="safe relative file"):
        native.relative_file(path)


def test_candidate_digest_keeps_modes_and_detects_content_changes(tmp_path):
    source = tmp_path / "entry.ts"
    source.write_bytes(b"export default function() {}")
    source.chmod(0o644)
    expected = hashlib.sha256(
        b"entry.ts\0" + b"100644\0" + hashlib.sha256(source.read_bytes()).digest()
    ).hexdigest()
    assert native.relative_file("folder//entry.ts") == "folder/entry.ts"
    assert native.tree_digest(tmp_path) == expected
    config = {
        **CONFIG,
        "candidate_root": str(tmp_path),
        "candidate_entry": "entry.ts",
        "candidate_digest": expected,
    }
    native.validate_config(config)
    source.chmod(0o755)
    with pytest.raises(ValueError, match="Candidate content identity differs"):
        native.validate_config(config)
    source.chmod(0o644)
    source.write_text("changed")
    with pytest.raises(ValueError, match="Candidate content identity differs"):
        native.validate_config(config)


def test_candidate_digest_rejects_links(tmp_path):
    (tmp_path / "link").symlink_to(tmp_path / "unavailable")
    with pytest.raises(ValueError, match="symlinks are forbidden"):
        native.tree_digest(tmp_path)


@pytest.mark.parametrize(
    "patch,message",
    [
        ({"image": "latest"}, "immutable"),
        ({"timeout": float("nan")}, "positive and finite"),
        ({"candidate_entry": "entry.ts"}, "root, entry and digest together"),
        ({"unknown": True}, "Unsupported"),
    ],
)
def test_configuration_rejects_invalid_existing_fields(patch, message):
    with pytest.raises(ValueError, match=message):
        native.validate_config({**CONFIG, **patch})


def test_harness_specific_configuration_is_not_normalized():
    native.validate_config({**CONFIG, "timeout": None}, harness="pi")
    with pytest.raises(ValueError, match="standalone DeepSeek gateway"):
        native.validate_config({**CONFIG, "timeout": None}, harness="deepseek_harness")
    with pytest.raises(ValueError, match="context_window requires the openai-completions route"):
        native.validate_config(
            {**CONFIG, "context_window": 4096}, harness="deepseek_harness"
        )
    native.validate_config(
        {**CONFIG, "timeout": None, "context_window": 4096, "model_api": "openai-completions"},
        harness="deepseek_harness",
    )


def test_process_configuration_preserves_private_root_and_platform_checks(tmp_path):
    pytest.importorskip("psutil")
    root = tmp_path / "processes"
    root.mkdir(mode=0o700)
    config = {"pi_bin": sys.executable, "process_root": str(root)}
    root.chmod(0o755)
    with pytest.raises(ValueError, match="private directory permissions"):
        native.validate_process_settings(config, "pi_bin")
    root.chmod(0o700)
    with pytest.raises(ValueError, match="exactly one"):
        native.validate_process_settings(
            {**config, "dsh_python": sys.executable}, "pi_bin"
        )
    if sys.platform in {"linux", "darwin"}:
        native.validate_process_settings(config, "pi_bin")
    else:
        with pytest.raises(ValueError, match="requires Linux"):
            native.validate_process_settings(config, "pi_bin")


def test_podman_cleanup_preserves_label_and_bounded_removal_protocol():
    calls = []

    class Runtime:
        def list_ids(self, **kwargs):
            calls.append(("list", kwargs))
            return ["owned"]

        def stop(self, container, **kwargs):
            calls.append(("stop", container, kwargs))

        def rm(self, container, **kwargs):
            calls.append(("remove", container, kwargs))

    runtime = Runtime()
    with pytest.raises(ValueError, match="execution identifier"):
        native.cleanup_podman_execution("unsafe", runtime)
    assert not calls
    native.cleanup_podman_execution("a" * 32, runtime)
    assert calls == [
        ("list", {"labels": {"alphadiana.execution": "a" * 32}}),
        ("stop", "owned", {"stop_timeout": 0, "timeout": 10, "check": False}),
        (
            "remove",
            "owned",
            {"force": True, "ignore_missing": True, "check": True, "timeout": 15},
        ),
    ]
    calls.clear()
    native.remove_container(runtime, "caller-owned")
    assert [call[1] for call in calls] == ["caller-owned", "caller-owned"]


def test_podman_cleanup_preserves_removal_failure():
    from alphacore.execution.container_runtime.podman_cli import PodmanError, PodmanResult

    failure = PodmanError(PodmanResult(("podman", "stop"), 1, "", "permission denied"))

    class Runtime:
        def stop(self, *args, **kwargs):
            raise failure

    with pytest.raises(PodmanError) as caught:
        native.remove_container(Runtime(), "caller-owned")
    assert caught.value is failure


@pytest.mark.skipif(os.name != "posix", reason="owned process groups require POSIX")
def test_process_cleanup_validates_all_leases_and_pid_creation_before_killing(tmp_path):
    psutil = pytest.importorskip("psutil")
    execution_id = uuid4().hex
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True
    )
    try:
        directory = tmp_path / "leases" / execution_id
        directory.mkdir(parents=True)
        lease = {
            "schema": "alphadiana.native-process-lease.v1",
            "pid": process.pid,
            "create_time": psutil.Process(process.pid).create_time(),
        }
        record = directory / "leader.json"
        record.write_text(json.dumps(lease))
        malformed = directory / "invalid.json"
        malformed.write_text(json.dumps({"pid": True}))
        with pytest.raises(ValueError, match="invalid process cleanup lease"):
            native.cleanup_process_execution(execution_id, tmp_path)
        assert process.poll() is None and record.exists()
        malformed.unlink()
        record.write_text(
            json.dumps({**lease, "create_time": lease["create_time"] - 1})
        )
        native.cleanup_process_execution(execution_id, tmp_path)
        assert process.poll() is None and not directory.exists()
        directory.mkdir()
        record.write_text(json.dumps(lease))
        native.cleanup_process_execution(execution_id, tmp_path)
        assert process.wait(timeout=3) == -signal.SIGKILL
        assert not directory.exists()
        native.cleanup_process_execution(execution_id, tmp_path)
        with pytest.raises(ValueError, match="execution identifier"):
            native.cleanup_process_execution("unsafe", tmp_path)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=3)
