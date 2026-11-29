"""Requested native work files must survive teardown without escaping the workdir."""

import json
import os

import pytest

from alphadiana.harness._native.configuration import validate_config
from alphadiana.harness._native.deploy import bridge

CONFIG = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture",
    "api_base": "http://example.invalid/v1",
}


def test_export_only_declared_utf8_files_and_report_missing(tmp_path):
    (tmp_path / "probe.cc").write_text("int main() { return 0; }")
    (tmp_path / "private.txt").write_text("not selected")
    files, missing = bridge.collect_output_files(tmp_path, ["probe.cc", "finding.json"])
    assert files == {"probe.cc": "int main() { return 0; }"}
    assert missing == ["finding.json"]
    validate_config({**CONFIG, "output_files": ["probe.cc"]})


@pytest.mark.parametrize(
    "names",
    [
        "probe.cc",
        ["../secret"],
        ["probe.cc\0"],
        ["/etc/passwd"],
        ["x/../secret"],
        ["."],
        ["a", "a"],
        [1],
        ["a//b"],
        ["x\\y"],
        [str(i) for i in range(17)],
    ],
)
def test_export_configuration_rejected_before_runtime(names):
    with pytest.raises(ValueError):
        validate_config({**CONFIG, "output_files": names})


def test_deepseek_rejects_pi_request_budget():
    with pytest.raises(ValueError, match="max_model_calls requires Pi"):
        validate_config({**CONFIG, "max_model_calls": 2}, harness="deepseek_harness")


@pytest.mark.parametrize(
    "kind",
    ["file_symlink", "directory_symlink", "fifo", "hardlink", "oversize", "binary"],
)
def test_export_rejects_unsafe_or_oversize_inputs(tmp_path, kind):
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "outside"
    outside.write_text("not public")
    target = work / "output.txt"
    name = "output.txt"
    if kind == "file_symlink":
        target.symlink_to(outside)
    elif kind == "directory_symlink":
        (work / "nested").symlink_to(tmp_path, target_is_directory=True)
        name = "nested/outside"
    elif kind == "fifo":
        os.mkfifo(target)
    elif kind == "hardlink":
        os.link(outside, target)
    elif kind == "oversize":
        target.write_bytes(b"x" * (1024 * 1024 + 1))
    else:
        target.write_bytes(b"\xff")
    with pytest.raises((ValueError, OSError, UnicodeError)):
        bridge.collect_output_files(work, [name])


def test_bridge_collects_outputs_before_return(monkeypatch, tmp_path, capsys):
    import io

    work = tmp_path / "work"
    work.mkdir()
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    request = {
        "harness": "pi",
        "config": {"output_files": ["probe.cc"]},
        "work_dir": str(work),
        "input_dir": str(tmp_path / "input"),
    }
    monkeypatch.setattr(bridge.sys, "stdin", io.StringIO(json.dumps(request)))

    def run(_request):
        (work / "probe.cc").write_text("model-created bytes")
        return {"answer": "done", "finish_reason": "stop"}

    monkeypatch.setattr(bridge, "pi_run", run)
    bridge.main()
    result = json.loads(capsys.readouterr().out)
    assert result["workspace_file_contents"] == {"probe.cc": "model-created bytes"}
    assert result["missing_output_files"] == []


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"workspace_file_contents": {"unexpected": "x"}, "missing_output_files": []},
        {
            "workspace_file_contents": {"probe.cc": "x"},
            "missing_output_files": ["probe.cc"],
        },
        {"workspace_file_contents": {"probe.cc": b"x"}, "missing_output_files": []},
        {
            "workspace_file_contents": {"probe.cc": "x" * (1024 * 1024 + 1)},
            "missing_output_files": [],
        },
    ],
)
def test_controller_rejects_incompatible_or_forged_exports(response):
    from alphadiana.harness._native.invocation import exported_response_files

    with pytest.raises((ValueError, TypeError)):
        exported_response_files(response, ["probe.cc"])


def test_controller_retains_declared_files_with_explicit_missing_list():
    from alphadiana.harness._native.invocation import exported_response_files

    response = {
        "workspace_file_contents": {"probe.cc": "generated source"},
        "missing_output_files": ["finding.json"],
    }
    assert exported_response_files(response, ["probe.cc", "finding.json"]) == {
        "probe.cc": "generated source"
    }


def test_combined_export_limit(tmp_path):
    names = [str(i) for i in range(5)]
    for name in names:
        (tmp_path / name).write_bytes(b"x" * (1024 * 1024))
    with pytest.raises(ValueError, match="Combined"):
        bridge.collect_output_files(tmp_path, names)


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_NATIVE_IMAGE"),
    reason="Set ALPHADIANA_NATIVE_IMAGE for the real Pi export boundary",
)
@pytest.mark.parametrize("finish_reason", ["stop", "length"])
def test_real_pi_exports_survive_container_removal(finish_reason):
    from alphacore.execution.container_runtime.podman_cli import PodmanCLI

    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.pi.agent import PiAgent
    from scripts.validation.native_model_fixture import model_server

    with model_server(
        shell_command="printf RETAINED > result.txt",
        final_finish_reason=finish_reason,
    ) as (endpoint, requests):
        agent = PiAgent()
        agent.setup(
            {
                "image": os.environ["ALPHADIANA_NATIVE_IMAGE"],
                "model": "fixture",
                "api_base": endpoint,
                "timeout": 60,
                "reasoning": "off",
                "model_compat": {
                    "thinkingFormat": "qwen-chat-template",
                    "supportsDeveloperRole": False,
                },
                "output_files": ["result.txt", "missing.txt"],
            }
        )
        try:
            response = agent.solve(
                BenchmarkTask("exports", "Run the shell task.", None)
            )
            assert response.finish_reason == finish_reason
            assert response.workspace_file_contents == {"result.txt": "RETAINED"}
            assert response.metadata["missing_output_files"] == ["missing.txt"]
            assert len(requests) == 2
            assert all(r["messages"][0]["role"] == "system" for r in requests)
            assert all(
                r["chat_template_kwargs"]["enable_thinking"] is False for r in requests
            )
            assert (
                PodmanCLI().list_ids(
                    labels={"alphadiana.execution": agent.execution_id}
                )
                == []
            )
        finally:
            agent.teardown()


def test_bridge_without_exports_keeps_legacy_response(monkeypatch, tmp_path, capsys):
    import io

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    request = {"harness": "pi", "config": {}, "work_dir": str(tmp_path / "work")}
    monkeypatch.setattr(bridge.sys, "stdin", io.StringIO(json.dumps(request)))
    expected = {"answer": "legacy answer", "finish_reason": "stop"}
    monkeypatch.setattr(bridge, "pi_run", lambda _: dict(expected))
    monkeypatch.setattr(
        bridge, "collect_output_files", lambda *a: pytest.fail("export is off")
    )
    bridge.main()
    assert json.loads(capsys.readouterr().out) == expected


@pytest.mark.parametrize("feature", [None, "output_files", "max_model_calls"])
def test_old_bridge_response_requires_no_upgrade_until_feature_enabled(
    monkeypatch, feature
):
    from types import SimpleNamespace

    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness._native import invocation
    from alphadiana.harness.pi.agent import PiAgent

    class LegacyRuntime:
        def rootless(self):
            return True

        def image_exists(self, image):
            return True

        def host_loopback_network(self, **kwargs):
            return "none"

        def stop(*args, **kwargs):
            return None

        def rm(*args, **kwargs):
            return None

        def create(*args, **kwargs):
            return None

        def start_attached(self, *args, **kwargs):
            request = json.loads(kwargs["input_text"])
            if feature:
                assert feature in request["config"]
            else:
                assert not {"output_files", "max_model_calls"}.intersection(
                    request["config"]
                )
            return SimpleNamespace(
                stdout=json.dumps({"answer": "legacy", "finish_reason": "stop"})
            )

    monkeypatch.setattr(invocation, "PodmanCLI", LegacyRuntime)
    agent = PiAgent()
    options = (
        {"output_files": ["candidate.cc"]}
        if feature == "output_files"
        else {"max_model_calls": 2}
        if feature
        else {}
    )
    agent.setup({**CONFIG, **options})
    try:
        if feature:
            with pytest.raises(
                RuntimeError, match="Native harness failed during protocol"
            ):
                agent.solve(BenchmarkTask("legacy", "question", None))
        else:
            result = agent.solve(BenchmarkTask("legacy", "question", None))
            assert result.answer == "legacy"
            assert result.workspace_file_contents == {}
            assert "missing_output_files" not in result.metadata
    finally:
        agent.teardown()
