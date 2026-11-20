"""Real preparation/planning contracts with constructed assets, not native acceptance."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark
from alphadiana.data_preprocess import OutputFormat, read_prepared
from alphadiana.data_preprocess.robotics import prepare_robodojo
from alphadiana.data_preprocess.robotics.protocols import robodojo_panel as panels
from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    TASK_HORIZONS,
)
from alphadiana.integrations.apollo import robotics as adapter
from alphadiana.integrations.apollo import robotics_worker as worker
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator


@pytest.fixture(params=[0, 1, 2])
def prepared(request, tmp_path, monkeypatch):
    """The real preparer freezes these opaque files; no simulator is imported."""
    group = request.param
    native = tmp_path / "native"
    monkeypatch.setattr(panels, "git_output", lambda *a: panels.ROBODOJO_REVISION)
    for case in panels.case_specs(group):
        layout = (
            native
            / f"Assets/Eval_Layout/RoboDojo/arx_x5/{group}/{case['runtime_task']}_{case['layout_id']}.json"
        )
        layout.parent.mkdir(parents=True, exist_ok=True)
        layout.write_text("{}")
        module = native / "task/RoboDojo/tasks" / f"{case['runtime_task']}.py"
        module.parent.mkdir(parents=True, exist_ok=True)
        module.write_text(
            f"class Task:\n def reset(self):\n  self.step_lim = {TASK_HORIZONS[case['task']]}\n"
        )
    for task, count, suffix in (
        ("imitate_sorting_sequence", 6, str(group)),
        ("make_kong", 4, ""),
    ):
        folder = native / "Assets/Traj/RoboDojo" / task / suffix
        folder.mkdir(parents=True)
        for index in range(count):
            (folder / f"{index}.pkl").write_bytes(b"opaque; never unpickle")
    root = tmp_path / "prepared"
    build = prepare_robodojo.prepare(
        native_checkout=native,
        eval_seed=group,
        output_root=root,
        output_format=OutputFormat.JSONL,
        extra_episode_steps=1000,
    )
    config = {"root": str(root), "task_indices": [8, 9, 6, 5]}
    return group, build, config


def actual_plans(group, build):
    """Use the public Apollo loader and planner over the actual prepared files."""
    from alphaapollo.workflows.config import DatasetConfig
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import build_robotics_episode_plan
    from alphaapollo.domains.robotics.planning.profile import (
        RobotEvaluationProfile,
        RobotSuiteProfile,
    )

    dataset = DatasetConfig(
        path=build.public_splits["test"],
        format="jsonl",
        split="test",
        input_key="statement",
        id_key="task_uid",
        metadata_keys=("domain", "group_id"),
        task_payload_path=build.private_splits["test"],
        task_payload_envelope="robot_task",
    )
    profile = RobotEvaluationProfile(
        profile_id="constructed-dojo-contract",
        authority_revision="constructed",
        benchmark="robodojo",
        benchmark_revision=panels.ROBODOJO_REVISION,
        rollouts_per_task=6,
        numpy_seed=0,
        simulator_seed=group,
        simulator_seed_scope="episode",
        camera_height=480,
        camera_width=640,
        settling_action=(0.0,) * 14,
        settling_steps=0,
        prediction_horizon=50,
        replan_steps=10,
        invalid_episode_retries=0,
        initial_state_selection="rollout_index",
        success_metric="backend_task_success",
        suites=(RobotSuiteProfile("robodojo", task_count=10, policy_horizon=2600),),
    )
    config = SimpleNamespace(
        dataset=dataset,
        evaluation_profile=profile,
        environment=SimpleNamespace(options={"backend": {"type": "robodojo"}}),
        execution=SimpleNamespace(
            scope="diagnostic",
            run_id="constructed",
            coverage=SimpleNamespace(
                suites=("robodojo",),
                rollouts=(0,),
                tasks=tuple(
                    f"robodojo:{i}:{tuple(TASK_HORIZONS)[i]}" for i in [5, 6, 8, 9]
                ),
            ),
        ),
    )
    inputs = load_prepared_inputs(config)
    return {
        e.task_index: e.to_dict()
        for e in build_robotics_episode_plan(
            config, inputs, driver_identity="constructed"
        )
    }


def test_real_preparation_and_apollo_planning_are_paired(prepared):
    group, build, config = prepared
    tasks = RoboDojoBenchmark().load_tasks(config)
    episodes = actual_plans(group, build)
    assert len(tasks) == len(episodes) == 4
    rows = read_prepared("robodojo_panel60", "v1", config["root"], split="test")
    assert {t.task_id for t in tasks} == {
        r.task_uid
        for r in rows
        if r.env_payload["task_index"] in [5, 6, 8, 9]
        and r.env_payload["case"]["rollout_index"] == 0
    }
    for task in tasks:
        task.ground_truth = "private evaluator answer"
        task.metadata["secret"] = "not an execution field"
        expected = adapter.expected_episode(task)
        assert "private evaluator answer" not in json.dumps(expected)
        assert "secret" not in expected
        assert expected["case"]["eval_seed"] == group
        assert expected["case"]["layout_id"] == expected["case"]["policy_rng_seed"] == 0
        worker.check_episode(expected, episodes[expected["task_index"]])


@pytest.mark.parametrize(
    "field,value",
    [
        ("reset_seed", 99),
        ("initial_state_index", 1),
        ("replan_steps", 5),
        ("policy_horizon", 1100),
        ("simulator_seed_scope", "task_environment"),
    ],
)
def test_wrong_native_plan_is_refused(prepared, field, value):
    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    expected = adapter.expected_episode(task)
    episode = actual_plans(group, build)[expected["task_index"]]
    episode[field] = value
    with pytest.raises(ValueError, match=field):
        worker.check_episode(expected, episode)


@pytest.mark.parametrize(
    "field", ["panel_sha256", "source_revision", "case", "extra_episode_steps"]
)
def test_wrong_prepared_identity_is_refused(prepared, field):
    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    expected = adapter.expected_episode(task)
    episode = actual_plans(group, build)[expected["task_index"]]
    episode["task"]["backend_metadata"][field] = "changed"
    with pytest.raises(ValueError, match=field):
        worker.check_episode(expected, episode)


def test_changed_panel_fails_before_dispatch(prepared):
    _, build, config = prepared
    path = build.root / "private/robodojo_panel.json"
    panel = json.loads(path.read_text())
    panel["cases"][0]["layout"]["sha256"] = "0" * 64
    path.write_text(json.dumps(panel))
    with pytest.raises(ValueError, match="native panel identity"):
        RoboDojoBenchmark().load_tasks(config)


@pytest.mark.parametrize(
    "options",
    [
        {"seed": 0},
        {"episodes": 2},
        {"task_indices": [True]},
        {"task_indices": [5, 5]},
        {"task_indices": [10]},
        {"task_indices": []},
    ],
)
def test_bad_selection_fails_before_opening_prepared_files(options, tmp_path):
    with pytest.raises(ValueError):
        RoboDojoBenchmark().load_tasks({"root": str(tmp_path / "missing"), **options})


@pytest.mark.parametrize(
    "driver,agent_class,scorer",
    [
        ("agent", adapter.ApolloRoboticsAgent, "apollo_robotics_episode"),
        ("direct", adapter.ApolloDirectVLAAgent, "apollo_direct_vla_episode"),
        ("replay", adapter.ApolloRoboticsReplayAgent, "apollo_robotics_replay_episode"),
    ],
)
def test_public_configuration_distinguishes_direct_and_agent(
    tmp_path, driver, agent_class, scorer
):
    path = tmp_path / "recipe.yaml"
    path.write_text("# constructed")
    settings = {
        "python_executable": sys.executable,
        "timeout": None if driver == "direct" else 300,
        "config_paths": {"case": str(path)},
    }
    config = ExperimentConfig(
        benchmark_name="robodojo",
        agent_name=agent_class.name,
        agent_version=agent_class.version,
        agent_config=settings,
        scorer_name=scorer,
        redo_all=True,
        task_retries=0,
        max_concurrent=1,
        num_samples=1,
    )
    assert not ConfigValidator().validate(config)
    config.scorer_name = "native_episode"
    assert any("scorer" in e for e in ConfigValidator().validate(config))


@pytest.mark.parametrize("manifest_driver", ["agent", "direct"])
def test_direct_score_cannot_accept_an_agent_manifest(
    prepared, monkeypatch, manifest_driver
):
    import alphaapollo.workflows.robotics as api

    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    episode = actual_plans(group, build)[task.metadata["robotics"]["task_index"]]
    manifest = {
        "method": {"driver": manifest_driver, "memory": None},
        "backend": {"type": "robodojo"},
        "evaluator": {"identity": "constructed"},
    }
    plan = {"entries": [{"episode": episode}], "run_manifest_digest": "fixed"}
    readback = SimpleNamespace(
        rejection=None,
        projection=SimpleNamespace(validity="VALID", error=None, correct=False),
    )
    monkeypatch.setattr(
        api, "read_robotics_episode_plan", lambda root: (manifest, plan)
    )
    monkeypatch.setattr(api, "read_episode", lambda *a, **kw: readback)
    if manifest_driver == "agent":
        with pytest.raises(ValueError, match="selected driver"):
            adapter.verified_episode(task, Path("constructed"), driver="direct")
    else:
        assert (
            adapter.verified_episode(task, Path("constructed"), driver="direct")[0]
            is readback
        )


def test_direct_worker_checks_recipe_driver_before_execution(
    prepared, tmp_path, monkeypatch
):
    import alphaapollo.workflows.robotics as api
    import alphaapollo.workflows.data as data

    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    episode = actual_plans(group, build)[task.metadata["robotics"]["task_index"]]
    path = tmp_path / "recipe.yaml"
    path.write_text("# constructed")
    recipe = SimpleNamespace(
        driver=SimpleNamespace(type="direct"),
        memory=None,
        workflow=None,
        execution=SimpleNamespace(resume=False, concurrency=1),
    )
    calls = []
    monkeypatch.setattr(api, "load_configured_robotics", lambda path: recipe)
    monkeypatch.setattr(data, "load_prepared_inputs", lambda config: [])
    monkeypatch.setattr(
        api,
        "build_robotics_episode_plan",
        lambda *a, **kw: [SimpleNamespace(to_dict=lambda: episode)],
    )
    monkeypatch.setattr(
        api, "run_robotics_evaluation", lambda *a, **kw: calls.append(kw)
    )
    request = {
        "config_path": str(path),
        "config_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "expected": adapter.expected_episode(task),
        "output_root": str(tmp_path / "result"),
        "driver": "direct",
    }
    worker.execute(request)
    assert len(calls) == 1
    recipe.driver.type = "agent"
    with pytest.raises(ValueError, match="selected direct driver"):
        worker.execute(request)
    assert len(calls) == 1


def test_native_case_numeric_types_are_part_of_identity(prepared):
    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    expected = adapter.expected_episode(task)
    episode = actual_plans(group, build)[expected["task_index"]]
    episode["task"]["backend_metadata"]["case"]["eval_seed"] = float(group)
    with pytest.raises(ValueError, match="case"):
        worker.check_episode(expected, episode)


def test_direct_dispatch_and_saved_score_keep_driver_identity(
    prepared, tmp_path, monkeypatch
):
    import alphaapollo.workflows.robotics as api

    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    episode = actual_plans(group, build)[task.metadata["robotics"]["task_index"]]
    task.metadata.update(
        execution_id="a" * 32,
        _lifecycle_path=str(tmp_path / "run/lifecycle/task.jsonl"),
    )
    path = tmp_path / "recipe.yaml"
    path.write_text("# constructed")
    seen = []

    def execute(argv, **options):
        request = json.loads(Path(argv[-1]).read_text())
        seen.append((request, options))
        root = Path(request["output_root"])
        root.mkdir()
        (root / "episode_plan.json").write_text("{}")

    manifest = {
        "method": {"driver": "direct", "memory": None},
        "backend": {"type": "robodojo"},
        "evaluator": {"identity": "constructed"},
    }
    plan = {"entries": [{"episode": episode}], "run_manifest_digest": "fixed"}
    readback = SimpleNamespace(
        rejection=None,
        projection=SimpleNamespace(
            validity="VALID",
            error=None,
            correct=False,
            episode_id="constructed-episode",
            terminal_reason="policy_horizon",
            policy_steps=2100,
        ),
        record=SimpleNamespace(metrics_evidence_status="not_collected"),
    )
    monkeypatch.setattr(adapter, "run_native", execute)
    monkeypatch.setattr(
        api, "read_robotics_episode_plan", lambda root: (manifest, plan)
    )
    monkeypatch.setattr(api, "read_episode", lambda *a, **kw: readback)
    agent = adapter.ApolloDirectVLAAgent()
    agent.setup(
        {
            "python_executable": sys.executable,
            "timeout": None,
            "config_paths": {task.task_id: str(path)},
        }
    )
    response = agent.solve(task)
    assert seen[0][0]["driver"] == "direct" and seen[0][1]["timeout"] is None
    scorer = adapter.ApolloDirectVLAScorer()
    assert scorer.score(task, response).correct is False
    records = [{"task_id": task.task_id, "metadata": response.metadata}]
    plan_path = Path(seen[0][0]["output_root"]) / "episode_plan.json"
    artifacts = SimpleNamespace(records=lambda: records, file=lambda *a: plan_path)
    assert scorer.rescore(task, response, artifacts=artifacts).correct is False
    manifest["method"]["driver"] = "agent"
    with pytest.raises(ValueError, match="selected driver"):
        scorer.rescore(task, response, artifacts=artifacts)


def test_every_apollo_adapter_driver_is_accepted_by_the_worker_and_readback():
    from alphadiana.integrations.apollo.robotics_worker import APOLLO_DRIVERS

    classes = [
        value
        for value in vars(adapter).values()
        if isinstance(value, type)
        and issubclass(
            value, (adapter.ApolloRoboticsAgent, adapter.ApolloRoboticsScorer)
        )
    ]
    assert (
        {cls.driver for cls in classes}
        == APOLLO_DRIVERS
        == {"agent", "direct", "replay"}
    )


def test_replay_dispatch_and_score_keep_the_replay_driver(
    prepared, tmp_path, monkeypatch
):
    import alphaapollo.workflows.robotics as api

    group, build, config = prepared
    task = RoboDojoBenchmark().load_tasks(config)[0]
    episode = actual_plans(group, build)[task.metadata["robotics"]["task_index"]]
    task.metadata.update(
        execution_id="b" * 32,
        _lifecycle_path=str(tmp_path / "run/lifecycle/task.jsonl"),
    )
    path = tmp_path / "replay.yaml"
    path.write_text("# constructed")
    seen = []

    def execute(argv, **options):
        request = json.loads(Path(argv[-1]).read_text())
        seen.append((request, options))
        root = Path(request["output_root"])
        root.mkdir()
        (root / "episode_plan.json").write_text("{}")

    manifest = {
        "method": {"driver": "replay", "memory": None},
        "backend": {"type": "robodojo"},
        "evaluator": {"identity": "constructed"},
    }
    plan = {"entries": [{"episode": episode}], "run_manifest_digest": "fixed"}
    readback = SimpleNamespace(
        rejection=None,
        projection=SimpleNamespace(
            validity="VALID",
            error=None,
            correct=True,
            episode_id="replayed-episode",
            terminal_reason="native_success",
            policy_steps=12,
        ),
        record=SimpleNamespace(metrics_evidence_status="not_collected"),
    )
    monkeypatch.setattr(adapter, "run_native", execute)
    monkeypatch.setattr(
        api, "read_robotics_episode_plan", lambda root: (manifest, plan)
    )
    monkeypatch.setattr(api, "read_episode", lambda *a, **kw: readback)
    agent = adapter.ApolloRoboticsReplayAgent()
    agent.setup(
        {
            "python_executable": sys.executable,
            "timeout": 7800,
            "config_paths": {task.task_id: str(path)},
        }
    )
    response = agent.solve(task)
    assert seen[0][0]["driver"] == "replay" and seen[0][1]["timeout"] == 7800
    result = adapter.ApolloRoboticsReplayScorer().score(task, response)
    assert result.correct is True and result.metadata["policy_steps"] == 12
    manifest["method"]["driver"] = "agent"
    with pytest.raises(ValueError, match="selected driver"):
        adapter.ApolloRoboticsReplayScorer().score(task, response)
