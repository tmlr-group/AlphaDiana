"""Software-only image preparation, reuse and failure publication contracts."""

import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from alphadiana.harness.environments.base import ExecutionResult
from alphadiana.harness.opencode.installation import OpenCodeInstallation
from alphadiana.harness.opencode.preparation import (
    prepare_opencode,
    validate_prepared_runtime,
)

BASE = "sha256:" + "a" * 64
PREPARED = "sha256:" + "b" * 64


class PodmanFixture:
    """Constructed transport fixture; live Podman has a separate acceptance check."""

    def __init__(self):
        self.version = "1.3.2"
        self.starts = []
        self.removed = []
        self.installs = 0
        self.failure = None
        self.images = {BASE}
        self.removed_images = []
        self.start_failure = None
        self.commit_failure = None
        self.preparation_home = False
        self.exec_envs = []

    def inspect(self, image, **options):
        identity = image if image in self.images else BASE
        return SimpleNamespace(
            stdout=json.dumps(
                [
                    {
                        "Id": identity,
                        "Architecture": "amd64",
                        "Os": "linux",
                        "Config": {"User": ""},
                    }
                ]
            )
        )

    def image_exists(self, image, **options):
        return image in self.images

    def run(self, image, **options):
        self.starts.append((image, options))
        if self.start_failure:
            raise self.start_failure
        return SimpleNamespace(stdout="owned-container")

    def exec(self, container, command, **options):
        assert container == "owned-container"
        text = " ".join(command)
        self.exec_envs.append((text, options.get("env", {})))
        if "opencode --version" in text:
            self.preparation_home = True
        if text == "rm -rf /tmp/alphadiana-prepare-home":
            self.preparation_home = False
        if self.failure:
            raise self.failure
        if "npm ls" in text:
            return SimpleNamespace(
                returncode=0, stdout='{"dependencies":{}}\n', stderr=""
            )
        if "npm install -g" in text:
            self.installs += 1
            self.version = "1.3.3"
        return SimpleNamespace(returncode=0, stdout=self.version + "\n", stderr="")

    def commit(self, container, **options):
        assert not self.preparation_home
        self.images.update({PREPARED, options["reference"]})
        if self.commit_failure:
            raise self.commit_failure
        return SimpleNamespace(stdout=PREPARED)

    def rm(self, container, **options):
        self.removed.append(container)

    def remove_image(self, image, **options):
        self.removed_images.append(image)
        self.images.remove(image)


def config(**extra):
    return {
        "controller_mode": "podman",
        "controller_image": "fixture-base",
        "opencode_version": "1.3.3",
        **extra,
    }


def test_preparation_is_reused_without_run_inputs(tmp_path):
    runtime = PodmanFixture()
    original = prepare_opencode(
        config(api_key="private", system_prompt="task state"),
        cache_dir=tmp_path,
        runtime=runtime,
    )
    reused = prepare_opencode(
        config(api_key="different"), cache_dir=tmp_path, runtime=runtime
    )
    assert original["image"] == reused["image"] == PREPARED
    assert original["actual_version"] == "1.3.3"
    assert original["reused"] is False and reused["reused"] is True
    assert runtime.installs == 1 and len(runtime.starts) == 1
    assert runtime.starts[0][1]["env"] == {"HOME": "/tmp/alphadiana-prepare-home"}
    assert "volumes" not in runtime.starts[0][1]
    assert "--http-proxy=false" in runtime.starts[0][1]["extra_args"]
    assert runtime.starts[0][1]["remove"] is True
    assert runtime.starts[0][1]["command"][1].startswith("sleep ")
    assert "infinity" not in runtime.starts[0][1]["command"][1]
    assert runtime.removed == ["owned-container"]
    assert "private" not in json.dumps(original)


def test_concurrent_preparations_publish_one_completed_image(tmp_path):
    runtime = PodmanFixture()
    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(
            pool.map(
                lambda _: prepare_opencode(
                    config(), cache_dir=tmp_path, runtime=runtime
                ),
                range(4),
            )
        )
    assert len({receipt["image"] for receipt in receipts}) == 1
    assert len(runtime.starts) == 1
    assert sum(not receipt["reused"] for receipt in receipts) == 1


@pytest.mark.parametrize(
    "failure", [RuntimeError("install failed"), KeyboardInterrupt()]
)
def test_failed_preparation_keeps_no_usable_receipt_and_cleans_owned_container(
    tmp_path, failure
):
    runtime = PodmanFixture()
    runtime.failure = failure
    with pytest.raises(type(failure)):
        prepare_opencode(config(), cache_dir=tmp_path, runtime=runtime)
    assert not list(tmp_path.glob("*.json"))
    assert runtime.removed == ["owned-container"]


def test_recipe_and_receipt_bind_software_inputs(tmp_path):
    runtime = PodmanFixture()
    receipt = prepare_opencode(config(), cache_dir=tmp_path, runtime=runtime)
    changed = {**receipt, "requested_version": "9.9.9", "actual_version": "9.9.9"}
    with pytest.raises(ValueError, match="recipe identity"):
        validate_prepared_runtime(changed)
    with pytest.raises(ValueError, match="does not match"):
        validate_prepared_runtime(receipt, version="1.3.2")
    with pytest.raises(ValueError, match="exact package version"):
        prepare_opencode(
            config(opencode_version="latest"), cache_dir=tmp_path, runtime=runtime
        )


def test_preinstalled_policy_does_not_install_missing_program():
    calls = []

    def execute(command):
        calls.append(command)
        return ExecutionResult(127, "", "missing", 0)

    with pytest.raises(RuntimeError, match="preinstalled"):
        OpenCodeInstallation.from_config(config()).ensure(execute, allow_install=False)
    assert len(calls) == 1


def test_matching_preinstalled_version_never_runs_installer():
    calls = []

    def execute(command):
        calls.append(command)
        return ExecutionResult(0, "1.3.3\n", "", 0)

    receipt = OpenCodeInstallation.from_config(
        config(install_opencode_command="must not run")
    ).ensure(execute)
    assert receipt["actual_version"] == "1.3.3" and not receipt["installed"]
    assert len(calls) == 1


def test_runner_checks_resume_identity_before_replacing_manifest(tmp_path, monkeypatch):
    from alphadiana.harness.base import Agent, AgentResponse
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.runner import Runner
    from alphadiana.workflows.setup.components import (
        AgentRegistry,
        register_builtin_components,
    )

    register_builtin_components()
    seen = []

    class Subject(Agent):
        def setup(self, config):
            self.version = config["software_version"]

        def execution_identity(self):
            return {"version": self.version}

        def validate_resume(self, manifest, *, has_results):
            seen.append(has_results)
            if (
                has_results
                and manifest.get("agent_identity") != self.execution_identity()
            ):
                raise ValueError("runtime identity changed")

        def solve(self, task, sandbox=None):
            return AgentResponse(answer="2")

    monkeypatch.setitem(AgentRegistry._registry, "resume_fixture", Subject)
    config = ExperimentConfig(
        agent_name="resume_fixture",
        agent_version="deployment",
        agent_config={"software_version": "1.3.2"},
        benchmark_name="custom",
        benchmark_config={
            "problems": [{"id": "one", "problem": "1+1?", "answer": "2"}]
        },
        scorer_name="numeric",
        run_id="resume",
        output_dir=str(tmp_path),
        task_retries=0,
    )

    def execute():
        runner = Runner(config)
        try:
            runner.setup()
            return runner.run()
        finally:
            runner.teardown()

    assert execute().valid_scored == 1
    before = (tmp_path / "resume.jsonl").read_bytes()
    assert execute().valid_scored == 1
    config.agent_config["software_version"] = "1.3.3"
    with pytest.raises(ValueError, match="runtime identity changed"):
        execute()
    assert seen == [False, True]

    class OtherHarness(Agent):
        def setup(self, config):
            pass

        def solve(self, task, sandbox=None):
            pytest.fail("changed harness must not run against saved pinned results")

    monkeypatch.setitem(AgentRegistry._registry, "other_fixture", OtherHarness)
    config.agent_name = "other_fixture"
    with pytest.raises(ValueError, match="runtime identity changed"):
        execute()
    assert (tmp_path / "resume.jsonl").read_bytes() == before


@pytest.mark.parametrize(
    "failure", [TimeoutError("startup deadline"), KeyboardInterrupt()]
)
def test_interrupted_startup_cleans_only_the_owned_name(tmp_path, failure):
    runtime = PodmanFixture()
    runtime.start_failure = failure
    with pytest.raises(type(failure)):
        prepare_opencode(config(), cache_dir=tmp_path, runtime=runtime)
    assert runtime.removed == [runtime.starts[0][1]["name"]]
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("boundary", ["commit", "publication", "after-replacement"])
def test_unpublished_images_are_owned_and_reclaimed(tmp_path, monkeypatch, boundary):
    import alphadiana.harness.opencode.preparation as module

    runtime = PodmanFixture()
    publish = module.atomic_json
    if boundary == "commit":
        runtime.commit_failure = TimeoutError("commit reply lost")
    else:

        def fail(path, value):
            if boundary == "after-replacement":
                publish(path, value)
            raise OSError("cache fsync or space failure")

        monkeypatch.setattr(module, "atomic_json", fail)
    with pytest.raises((OSError, TimeoutError)):
        prepare_opencode(config(), cache_dir=tmp_path, runtime=runtime)
    assert runtime.removed == ["owned-container"]
    if boundary == "after-replacement":
        assert not runtime.removed_images
        assert len(list(tmp_path.glob("*.json"))) == 1
    else:
        assert len(runtime.removed_images) == 1
        assert runtime.removed_images[0].startswith(
            "localhost/alphadiana-opencode-prepared:"
        )
        assert not list(tmp_path.glob("*.json"))


def test_removing_a_saved_runtime_pin_cannot_reuse_scores():
    from alphadiana.harness.opencode.agent import OpenCodeAgent

    agent = OpenCodeAgent()
    agent._installation = OpenCodeInstallation("", None)
    with pytest.raises(ValueError, match="runtime identity changed"):
        agent.validate_resume(
            {"agent_identity": {"opencode_version": "1.3.2"}}, has_results=True
        )
    agent.validate_resume(
        {}, has_results=True
    )  # Unpinned legacy resume remains supported.


def test_unknown_pinned_runtime_cannot_bypass_controller_image_binding():
    from alphadiana.harness.opencode.agent import OpenCodeAgent

    with pytest.raises(ValueError, match="runtime must"):
        OpenCodeAgent._validate_software_config(config(runtime="podman"))


def test_interleaved_sandboxes_retain_their_own_observed_version():
    import threading
    from alphadiana.harness.opencode.container_runtime import (
        OpenCodeContainerRuntimeManager,
    )

    runtime = OpenCodeContainerRuntimeManager(
        {"api_base": "http://fixture/v1", "capture_logprobs": False}
    )
    barrier = threading.Barrier(2)

    class Sandbox:
        def __init__(self, version):
            self.version = self.sandbox_id = version

        def upload(self, path, data):
            pass

        def metadata(self):
            return {}

        def execute(self, command):
            if "opencode --version" in command:
                return SimpleNamespace(exit_code=0, stdout=self.version, stderr="")
            if "opencode run" in command:
                barrier.wait(timeout=3)
            return SimpleNamespace(exit_code=0, stdout="2", stderr="")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda version: runtime.run_task(
                    Sandbox(version), "1+1?", model_name="fixture"
                ),
                ["1.3.2", "1.3.3"],
            )
        )
    assert [
        result["opencode_installation"]["actual_version"] for result in results
    ] == ["1.3.2", "1.3.3"]


@pytest.mark.parametrize("runtime_selector", [None, ""])
def test_null_runtime_uses_immutable_controller_identity(runtime_selector):
    from alphadiana.harness.opencode.agent import OpenCodeAgent

    runtime = PodmanFixture()
    agent = OpenCodeAgent()
    try:
        agent.setup(
            config(
                runtime=runtime_selector,
                _podman_runtime=runtime,
                model="custom/fixture",
                api_base="http://fixture/v1",
                capture_logprobs=False,
            )
        )
        assert agent.execution_identity()["image"] == BASE
        assert agent.execution_identity()["runtime"] == "podman"
    finally:
        agent.teardown()


@pytest.mark.parametrize("npm_state", ["missing", "broken"])
def test_existing_node_without_working_npm_bootstraps_the_bundled_runtime(
    tmp_path, monkeypatch, npm_state
):
    import os
    import subprocess
    import alphadiana.harness.opencode.installation as module

    commands = tmp_path / "bin"
    commands.mkdir()
    marker = tmp_path / "bootstrapped"
    scripts = {
        "node": "exit 0",
        "xz": "exit 0",
        "rm": "exit 0",
        "wget": 'printf bootstrap > "$BOOTSTRAP_MARKER"; exit 23',
    }
    if npm_state == "broken":
        scripts["npm"] = "exit 1"
    for name, body in scripts.items():
        path = commands / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o700)
    monkeypatch.setattr(module, "NODE_RUNTIME_BIN", str(tmp_path / "private-node-bin"))
    result = subprocess.run(
        ["/bin/sh", "-c", module.install_command("1.3.3")],
        env={**os.environ, "PATH": str(commands), "BOOTSTRAP_MARKER": str(marker)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 23, result.stderr
    assert marker.read_text() == "bootstrap"


def test_proxy_credentials_are_transient_installer_inputs(tmp_path, monkeypatch):
    marker = "http://synthetic-user:synthetic-password@127.0.0.1:9"
    monkeypatch.setenv("HTTP_PROXY", marker)
    runtime = PodmanFixture()
    receipt = prepare_opencode(config(), cache_dir=tmp_path, runtime=runtime)
    assert marker not in json.dumps(runtime.starts)
    installer = [env for text, env in runtime.exec_envs if "npm install -g" in text]
    assert installer[0]["HTTP_PROXY"] == marker
    assert all(
        not env for text, env in runtime.exec_envs if "opencode --version" in text
    )
    assert marker not in json.dumps(receipt)


def test_proxy_transport_failure_has_a_sanitized_error(tmp_path):
    from alphacore.execution.container_runtime.podman_cli import (
        PodmanError,
        PodmanResult,
    )

    runtime = PodmanFixture()
    runtime.failure = PodmanError(
        PodmanResult(
            ("podman", "exec", "HTTP_PROXY=private-value"), 124, "", "private-value"
        )
    )
    with pytest.raises(RuntimeError, match="exec failed") as caught:
        prepare_opencode(config(), cache_dir=tmp_path, runtime=runtime)
    assert "private-value" not in str(caught.value)
    assert runtime.removed == ["owned-container"]


def test_cross_sample_reset_rejects_a_retargeted_controller_tag(tmp_path):
    from alphadiana.harness.opencode.agent import OpenCodeAgent
    from alphadiana.workflows.runner import Runner
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.setup.components import register_builtin_components

    register_builtin_components()
    runtime = PodmanFixture()
    current = [BASE]

    def inspect(image, **kwargs):
        return SimpleNamespace(
            stdout=json.dumps(
                [
                    {
                        "Id": current[0],
                        "Os": "linux",
                        "Architecture": "amd64",
                        "Config": {"User": ""},
                    }
                ]
            )
        )

    runtime.inspect = inspect
    settings = config(
        _podman_runtime=runtime,
        model="custom/fixture",
        api_base="http://fixture/v1",
        capture_logprobs=False,
        memory_scope="cross_sample",
        persistent_memory=True,
    )
    subject = OpenCodeAgent()
    subject.setup(settings)
    runner = Runner(
        ExperimentConfig(
            agent_name="opencode",
            agent_version="v1",
            benchmark_name="custom",
            scorer_name="numeric",
            agent_config=settings,
            output_dir=str(tmp_path),
        )
    )
    runner.agent = subject
    current[0] = PREPARED
    try:
        with pytest.raises(ValueError, match="identity changed during state reset"):
            runner._reset_cross_sample_state(None)
        assert runner.agent is subject
        assert subject.execution_identity()["image"] == BASE
    finally:
        runner.teardown()


def test_sigterm_unwinds_owned_preparation_in_a_real_process(tmp_path):
    import subprocess
    import sys
    import time
    from pathlib import Path

    ready, removed = tmp_path / "ready", tmp_path / "removed"
    script = f"""
import runpy,time
from pathlib import Path
from alphadiana.harness.opencode.preparation import prepare_opencode
fixture=runpy.run_path({str(Path(__file__).resolve())!r})
runtime=fixture['PodmanFixture']()
def execute(*args,**kwargs):
    Path({str(ready)!r}).write_text('ready')
    time.sleep(120)
def remove(container,**kwargs):
    Path({str(removed)!r}).write_text(container)
runtime.exec=execute
runtime.rm=remove
prepare_opencode(fixture['config'](),cache_dir={str(tmp_path / "cache")!r},runtime=runtime)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(150):
            if ready.exists() or process.poll() is not None:
                break
            time.sleep(0.02)
        assert ready.exists(), process.communicate(timeout=3)
        process.terminate()
        stdout, stderr = process.communicate(timeout=5)
        assert process.returncode == 143, stdout + stderr
        assert removed.read_text() == "owned-container"
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=3)


def test_preparation_retains_an_embedding_signal_owner(tmp_path):
    import signal

    previous = signal.getsignal(signal.SIGTERM)

    def owner(signum, frame):
        pass

    try:
        signal.signal(signal.SIGTERM, owner)
        prepare_opencode(config(), cache_dir=tmp_path, runtime=PodmanFixture())
        assert signal.getsignal(signal.SIGTERM) is owner
    finally:
        signal.signal(signal.SIGTERM, previous)
