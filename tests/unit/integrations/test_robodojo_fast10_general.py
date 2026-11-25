"""Fast-subset general baselines: frozen served recipes paired with every Fast case."""

from __future__ import annotations

import json

import sys
from pathlib import Path

import pytest
import yaml

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark
from alphadiana.data_preprocess.robotics import prepare_robodojo
from alphadiana.data_preprocess.robotics.protocols import robodojo_fast10 as fast10
from alphadiana.data_preprocess.robotics.protocols import robodojo_panel as panels
from alphadiana.integrations.apollo import robodojo_fast10_general as general
from alphadiana.harness.pi.version import pinned_pi_version
from alphadiana.integrations.apollo import robot_pi
from alphadiana.integrations.apollo import robotics as adapter
from alphadiana.integrations.apollo import robotics_worker as worker
from alphadiana.integrations.apollo.robotics_gate import check_recipe_summary
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator

apollo = pytest.importorskip("alphaapollo")
# The reporting gate accepts only workers started through Apollo's rd-sim launcher.
LAUNCHER = [
    "python3",
    "-m",
    "alphaapollo.domains.robotics.runtime.backends.robodojo.rdsim_launch",
]
METHOD = (
    Path(apollo.__file__).resolve().parents[1]
    / "examples/robotics/configs/runs/robodojo_general_served.yaml"
)


@pytest.fixture
def fast(tmp_path, monkeypatch):
    if not METHOD.is_file():
        pytest.skip(
            "AlphaApollo checkout with robodojo_general_served.yaml is required"
        )
    native = tmp_path / "native"
    monkeypatch.setattr(panels, "git_output", lambda *a: panels.ROBODOJO_REVISION)
    for case in fast10.case_specs():
        for layout in range(3):
            name = f"{case['runtime_task']}_{layout}.json"
            path = native / "Assets/Eval_Layout/RoboDojo/arx_x5/1" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
        module = native / "task/RoboDojo/tasks" / f"{case['runtime_task']}.py"
        module.parent.mkdir(parents=True, exist_ok=True)
        horizon = fast10.TASK_HORIZONS[case["task"]]
        module.write_text(
            f"class Task:\n def reset(self):\n  self.step_lim = {horizon}\n"
        )
    build = prepare_robodojo.prepare(
        native_checkout=native,
        eval_seed=1,
        output_root=tmp_path / "prepared",
        dataset_name="robodojo_fast10",
        fast=True,
    )
    # A pinned Pi install: the executable lives inside its npm package.
    package = tmp_path / "pi/node_modules/@earendil-works/pi-coding-agent"
    (package / "dist").mkdir(parents=True, exist_ok=True)
    (package / "package.json").write_text(
        json.dumps(
            {"name": "@earendil-works/pi-coding-agent", "version": pinned_pi_version()}
        )
    )
    pi_bin = package / "dist" / "cli.js"
    pi_bin.write_text(f"#!/bin/sh\necho {pinned_pi_version()}\n")
    pi_bin.chmod(0o755)
    (tmp_path / "pi-root").mkdir(mode=0o700)
    for name, value in {
        "ALPHAAPOLLO_ROBODOJO_DATASET": build.root,
        "ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT": tmp_path / "artifacts",
        "ALPHAAPOLLO_ROBOTICS_RUN_DIR": tmp_path / "run",
        "APOLLO_ROBODOJO_CHECKOUT": native,
        "APOLLO_ROBODOJO_WORKER_LAUNCHER": tmp_path / "worker.sh",
        "APOLLO_ROBODOJO_CHECKPOINT_SHA256": "0" * 64,
        "PI_BIN": pi_bin,
        "PI_PROCESS_ROOT": tmp_path / "pi-root",
        "PI_IMAGE": "sha256:" + "a" * 64,
        "OPENAI_MODEL_NAME": "qwen3.8-27b-fp8",
        "OPENAI_BASE_URL": "http://127.0.0.1:19400/v1",
        "OPENAI_API_KEY": "sk-not-written",
    }.items():
        monkeypatch.setenv(name, str(value))
    return build, tmp_path


def _write(build, tmp_path, **options):
    return general.write(
        method=METHOD,
        root=tmp_path / "prepared",
        dataset_name="robodojo_fast10",
        python_executable=Path(sys.executable),
        output=tmp_path / "out",
        worker_command=LAUNCHER,
        **options,
    )


def test_one_recipe_set_and_one_experiment_per_mode(fast):
    build, tmp_path = fast
    slots = {"gpus": [0, 1], "per_gpu": 3, "worker_port_base": 19200, "stagger_s": 180}
    experiments = _write(build, tmp_path, gpu_slots=slots)
    assert set(experiments) == set(robot_pi.MODES)
    paths = None
    for mode, path in experiments.items():
        text = path.read_text()
        assert "sk-not-written" not in text  # credentials stay ${VAR} references
        raw = yaml.safe_load(text)
        config = raw["agent"]["config"]
        assert raw["agent"]["name"] == "apollo_robot_pi" and config["mode"] == mode
        assert config["timeout"] == 7800 and config["gpu_slots"] == slots
        assert raw["max_concurrent"] == 6
        assert config["pi"]["system_prompt"] == robot_pi.DEFAULT_SYSTEM_PROMPT
        assert config["pi"]["reasoning"] == "medium"
        assert config["pi"]["input_modalities"] == ["text", "image"]
        assert ("image" in config["pi"]) == (mode == "pi-coding")
        paths = paths or config["config_paths"]
        assert config["config_paths"] == paths  # both modes share the ten recipes
        loaded = ExperimentConfig.from_yaml(str(path))
        assert ConfigValidator().validate(loaded) == []
    assert len(paths) == 10


def test_each_recipe_plans_its_frozen_case_under_the_fast_clock(fast):
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import (
        build_robotics_episode_plan,
        load_configured_robotics,
    )
    from alphaapollo.workflows.setup.robotics import robodojo

    build, tmp_path = fast
    experiments = _write(build, tmp_path)
    raw = yaml.safe_load(experiments["llm-tools"].read_text())
    paths = raw["agent"]["config"]["config_paths"]
    tasks = RoboDojoBenchmark().load_tasks(raw["benchmark"]["config"])
    assert {t.task_id for t in tasks} == set(paths)
    for task in tasks:
        config = load_configured_robotics(Path(paths[task.task_id]))
        robodojo.validate_config(config)
        assert config.deployment.options["lifecycle"] == "external"
        assert config.runtimes["robot_agent"].options["agent"] == "served"
        (episode,) = build_robotics_episode_plan(
            config, load_prepared_inputs(config), driver_identity="constructed"
        )
        # The worker's own pre-execution pairing: case, layout, 50/10 and 6000 s.
        worker.check_episode(adapter.expected_episode(task), episode.to_dict(), "agent")
        # The reporting gate accepts it, including concurrent shared-VLA episodes.
        summary = worker.recipe_summary(paths[task.task_id])
        check_recipe_summary(summary, driver="agent", concurrent=True)
        assert summary["runtimes"]["robot_agent"]["type"] == "external"
        # apollo_robot_pi admits only a served agent runtime at the gate.
        assert summary["runtimes"]["robot_agent"]["agent"] == "served"


def test_case_selection_limits_the_run(fast):
    build, tmp_path = fast
    case = "build_tower__standard__g1__l1"
    experiments = _write(build, tmp_path, case_ids=(case,), modes=("llm-tools",))
    raw = yaml.safe_load(experiments["llm-tools"].read_text())
    assert raw["benchmark"]["config"]["case_ids"] == [case]
    assert raw["max_concurrent"] == 1
    tasks = RoboDojoBenchmark().load_tasks(raw["benchmark"]["config"])
    assert [t.metadata["robotics"]["case"]["case_id"] for t in tasks] == [case]
    with pytest.raises(ValueError, match="unknown Fast case_ids"):
        general.write(
            method=METHOD,
            root=tmp_path / "prepared",
            dataset_name="robodojo_fast10",
            python_executable=Path(sys.executable),
            output=tmp_path / "other",
            worker_command=LAUNCHER,
            case_ids=("build_tower__standard__g0__l0",),
        )


def test_api_endpoint_experiments_carry_the_provider_output_cap(fast):
    build, tmp_path = fast
    experiments = _write(build, tmp_path, endpoint="api", max_output_tokens=32768)
    for path in experiments.values():
        config = yaml.safe_load(path.read_text())["agent"]["config"]
        assert config["endpoint"] == "api" and config["pi"]["max_tokens"] == 32768
        assert ConfigValidator().validate(ExperimentConfig.from_yaml(str(path))) == []


def test_reportable_worker_runs_the_verified_composition_with_its_slot(
    fast, monkeypatch
):
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import load_configured_robotics

    build, tmp_path = fast
    experiment = yaml.safe_load(_write(build, tmp_path)["llm-tools"].read_text())
    task = RoboDojoBenchmark().load_tasks(experiment["benchmark"]["config"])[0]
    path = experiment["agent"]["config"]["config_paths"][task.task_id]
    monkeypatch.setenv("ALPHAAPOLLO_SERVED_MODEL_LABEL", "diana-pi:llm-tools:qwen")
    summary = worker.recipe_summary(path)
    request = {
        "config_path": path,
        "config_sha256": summary["sha256"],
        "composed_sha256": summary["composed_sha256"],
        "expected": adapter.expected_episode(task),
        "slot": {"worker_port": 19203},
        "concurrent": True,
    }
    config, _ = worker._admit(request, load_configured_robotics, load_prepared_inputs)
    assert config.environment.options["backend"]["options"]["port"] == 19203
    assert config.runtimes["robot_agent"].options["model"] == "diana-pi:llm-tools:qwen"
    monkeypatch.setenv("ALPHAAPOLLO_SERVED_MODEL_LABEL", "another-model")
    with pytest.raises(ValueError, match="Resolved Apollo recipe changed"):
        worker._admit(request, load_configured_robotics, load_prepared_inputs)
