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
        return SimpleNamespace(stdout="owned-container")

    def exec(self, container, command, **options):
        assert container == "owned-container"
        text = " ".join(command)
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
        self.images.add(PREPARED)
        return SimpleNamespace(stdout=PREPARED)

    def rm(self, container, **options):
        self.removed.append(container)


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
    assert seen == [False, True, True]
    assert (tmp_path / "resume.jsonl").read_bytes() == before
