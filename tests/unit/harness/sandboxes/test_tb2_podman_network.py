"""Only an omitted task-container network selects a version-aware default."""

import json
import subprocess

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphadiana.harness.sandboxes import terminal_bench2


def owner(tmp_path, payload, *, config=None, failed=False):
    calls = []

    def execute(argv, **kwargs):
        calls.append(argv)
        if argv[1:] == ["info", "--format=json"]:
            return subprocess.CompletedProcess(
                argv, 125 if failed else 0, payload, "probe failure"
            )
        if argv[1] == "run":
            return subprocess.CompletedProcess(argv, 0, "owned", "")
        if argv[1] == "exec":
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(argv)

    value = terminal_bench2.TerminalBench2ContainerMixin()
    value._setup_container_config(
        {
            "container_engine": "podman",
            "logs_base_dir": str(tmp_path),
            "forward_proxy_env": False,
            "podman_runtime": PodmanCLI(runner=execute),
            **(config or {}),
        }
    )
    return value, calls


@pytest.mark.parametrize(
    ("version", "network"),
    [
        ("4.9.5", "slirp4netns:allow_host_loopback=true"),
        ("5.8.2", "slirp4netns:allow_host_loopback=true"),
        ("6.0.2", "pasta"),
    ],
)
def test_omitted_network_selects_connected_server_before_container(
    tmp_path, version, network
):
    value, calls = owner(tmp_path, json.dumps({"version": {"Version": version}}))
    assert not calls
    assert (
        value._start_container(
            "image", tmp_path, BenchmarkTask("fixture", "public", "private")
        )
        == "owned"
    )
    assert calls[0] == ["podman", "info", "--format=json"]
    actual = next(call for call in calls if call[1] == "run")
    assert actual[actual.index("--network") + 1] == network
    assert actual[actual.index("--user") + 1] == "0:0"
    assert "--pull=never" in actual
    assert "--http-proxy=false" in actual
    assert "--rm" in actual


@pytest.mark.parametrize(
    "network",
    ["none", "host", "pasta", "slirp4netns:allow_host_loopback=true", "", None],
)
def test_explicit_policy_is_preserved_without_default_probe(tmp_path, network):
    value, calls = owner(
        tmp_path, "unreadable must not be queried", config={"podman_network": network}
    )
    value._start_container(
        "image", tmp_path, BenchmarkTask("fixture", "public", "private")
    )
    assert all(call[1] != "info" for call in calls)
    actual = next(call for call in calls if call[1] == "run")
    if network:
        assert actual[actual.index("--network") + 1] == network
    else:
        assert "--network" not in actual


@pytest.mark.parametrize(
    ("payload", "failed", "error"),
    [
        ("invalid", False, ValueError),
        ('{"version":{"Version":"7.0.0"}}', False, ValueError),
        ("", True, PodmanError),
    ],
)
def test_unknown_default_refuses_without_container_or_retry(
    tmp_path, payload, failed, error
):
    value, calls = owner(tmp_path, payload, failed=failed)
    with pytest.raises(error):
        value._start_container(
            "image", tmp_path, BenchmarkTask("fixture", "public", "private")
        )
    assert calls == [["podman", "info", "--format=json"]]


def test_docker_path_does_not_query_podman_or_add_network(tmp_path, monkeypatch):
    value, calls = owner(tmp_path, "unreadable", config={"container_engine": "docker"})
    docker_calls = []

    def execute(argv, **kwargs):
        docker_calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "docker-owned", "")

    monkeypatch.setattr(terminal_bench2.subprocess, "run", execute)
    assert (
        value._start_container(
            "image", tmp_path, BenchmarkTask("fixture", "public", "private")
        )
        == "docker-owned"
    )
    assert not calls
    assert len(docker_calls) == 2 and docker_calls[0][:2] == ["docker", "run"]
    assert docker_calls[1] == [
        "docker",
        "exec",
        "docker-owned",
        "mkdir",
        "-p",
        "/logs/verifier",
    ]
    assert "--network" not in docker_calls[0]
    assert "--add-host" in docker_calls[0]


def test_verifier_tools_directory_is_mounted_at_expected_path(tmp_path):
    tools = tmp_path / "verifier-tools"
    tools.mkdir()
    value, calls = owner(
        tmp_path,
        json.dumps({"version": {"Version": "6.0.2"}}),
        config={"verifier_tools_dir": str(tools)},
    )
    value._start_container(
        "image", tmp_path, BenchmarkTask("fixture", "public", "private")
    )
    run = next(call for call in calls if call[1] == "run")
    assert f"{tools}:/root/.local/bin:ro" in run


def test_missing_verifier_tools_directory_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="verifier_tools_dir"):
        owner(
            tmp_path,
            "unreadable",
            config={"verifier_tools_dir": str(tmp_path / "missing")},
        )
