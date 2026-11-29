"""Reject ambiguous generation policies before starting a native target."""

import sys
from pathlib import Path

import pytest

from alphadiana.harness._native import macos_sandbox, macos_process


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(macos_sandbox.sys, "platform", "darwin")
    return {
        "runtime": "process",
        "api_base": "http://127.0.0.1:18952/v1",
        "macos_sandbox": {"read_roots": [str(tmp_path.resolve())]},
    }


@pytest.mark.parametrize(
    "settings",
    [
        None,
        False,
        [],
        {},
        {"read_roots": []},
        {"read_roots": ["relative"]},
        {"read_roots": ["/"]},
        {"read_roots": [False]},
        {"read_roots": [], "allow_network": True},
    ],
)
def test_strict_policy(config, settings):
    config["macos_sandbox"] = settings
    with pytest.raises(ValueError, match="macos_sandbox"):
        macos_sandbox.validate_settings(config)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://127.0.0.1:123/v1",
        "http://localhost:123/v1",
        "http://127.0.0.1/v1",
        "http://remote.invalid:123/v1",
        "http://user:password@127.0.0.1:123/v1",
    ],
)
def test_only_fixed_local_model_endpoint(config, endpoint):
    config["api_base"] = endpoint
    with pytest.raises(ValueError, match="explicit HTTP"):
        macos_sandbox.validate_settings(config)


def test_symlink_runtime_grant_rejected(config, tmp_path):
    link = tmp_path / "alias"
    link.symlink_to(tmp_path, target_is_directory=True)
    config["macos_sandbox"]["read_roots"] = [str(link)]
    with pytest.raises(ValueError, match="canonical"):
        macos_sandbox.validate_settings(config)


@pytest.mark.parametrize(
    "extra",
    [{"runtime": "podman"}, {"tool_session": {}}, {"training": {"enabled": True}}],
)
def test_unsupported_execution_boundaries(config, extra):
    config.update(extra)
    with pytest.raises(ValueError, match="macos_sandbox"):
        macos_sandbox.validate_settings(config)


def test_legacy_and_protected_leases_have_distinct_strict_schema(tmp_path, config):
    invocation = "a" * 32
    path = tmp_path / f"macos-{invocation}.json"
    record = {
        "schema": macos_process.SCHEMA,
        "invocation": invocation,
        "uninspectable": [],
    }
    macos_process.validate_lease(path, record)
    record["sandbox_profile"] = macos_sandbox.profile(config, tmp_path)
    with pytest.raises(ValueError, match="invalid macOS"):
        macos_process.validate_lease(path, record)
    record["schema"] = macos_process.PROTECTED_SCHEMA
    macos_process.validate_lease(path, record)
    record["sandbox_profile"] = "(version 1)(allow default)"
    with pytest.raises(ValueError, match="invalid macOS"):
        macos_process.validate_lease(path, record)


@pytest.mark.skipif(sys.platform != "darwin", reason="native Mac only")
@pytest.mark.parametrize("mode", ["success", "error", "timeout"])
def test_protected_descendants_are_reclaimed_on_all_exit_paths(tmp_path, mode):
    import os
    import subprocess
    import sys

    import psutil

    from alphadiana.harness._native.process import run_native

    root = tmp_path / "invocation"
    root.mkdir()
    work = root / "work"
    work.mkdir()
    (root / "home").mkdir()
    leases = tmp_path / "leases"
    leases.mkdir(mode=0o700)
    pid_path = work / "pid"
    config = {
        "runtime": "process",
        "api_base": "http://127.0.0.1:18952/v1",
        "macos_sandbox": {
            "read_roots": [
                str(Path(p).resolve())
                for p in (sys.prefix, sys.base_prefix)
            ]
        },
    }
    code = (
        "import subprocess,os,time;from pathlib import Path;"
        "child=subprocess.Popen(['/bin/sleep','30'],start_new_session=True);"
        f"Path({str(pid_path)!r}).write_text(str(child.pid));"
        + (
            "time.sleep(30)"
            if mode == "timeout"
            else f"raise SystemExit({int(mode == 'error')})"
        )
    )
    kwargs = dict(
        cwd=work,
        env={"PATH": "/usr/bin:/bin", "HOME": str(root / "home")},
        log=root / "log",
        timeout=2,
        lease_dir=leases,
        sandbox_profile=macos_sandbox.profile(config, root),
    )
    try:
        if mode == "success":
            run_native([sys.executable, "-c", code], **kwargs)
        else:
            with pytest.raises(
                subprocess.TimeoutExpired if mode == "timeout" else RuntimeError
            ):
                run_native([sys.executable, "-c", code], **kwargs)
        pid = int(pid_path.read_text())
        assert (
            not psutil.pid_exists(pid)
            or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        )
        assert not list(leases.iterdir())
    finally:
        if pid_path.exists():
            pid = int(pid_path.read_text())
            if (
                psutil.pid_exists(pid)
                and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
            ):
                os.kill(pid, 9)
