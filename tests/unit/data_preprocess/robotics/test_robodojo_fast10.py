"""The frozen Fast subset: catalog, preparation, admission and Apollo pairing."""

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark
from alphadiana.data_preprocess import read_prepared
from alphadiana.data_preprocess.robotics import prepare_robodojo
from alphadiana.data_preprocess.robotics.protocols import robodojo_fast5x50 as fast5x50
from alphadiana.data_preprocess.robotics.protocols import robodojo_fast10 as fast10
from alphadiana.data_preprocess.robotics.protocols import robodojo_official as official
from alphadiana.data_preprocess.robotics.protocols import robodojo_panel as panels
from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    ROBODOJO_REVISION,
    validate_robodojo_task,
)
from alphadiana.integrations.apollo import robodojo_fast10 as recipes
from alphadiana.integrations.apollo import robotics as adapter
from alphadiana.integrations.apollo import robotics_worker as worker
from alphadiana.scorer.native_episode import _validate_case_layout
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator

CASE_IDS = [
    f"{task}__standard__g1__l{layout}"
    for task in (
        "arrange_largest_number",
        "classify_objects",
        "build_tower",
        "fold_clothes",
        "cover_blocks",
    )
    for layout in (0, 1)
]


def task_for(case, protocol=fast10.PROTOCOL):
    return SimpleNamespace(
        benchmark="robodojo",
        environment_version=ROBODOJO_REVISION,
        backend_metadata=dict(
            protocol=protocol,
            source_revision=ROBODOJO_REVISION,
            suite="robodojo",
            task_index=case["replica_id"],
            task_name=case["task"],
            native_task=case["runtime_task"],
            max_episode_steps=official.TASK_HORIZONS[case["task"]],
            case=case,
            panel_sha256="a" * 64,
        ),
    )


def test_fast_decoding_is_the_preregistered_50_10():
    assert (fast10.PREDICTION_HORIZON, fast10.REPLAN_STEPS) == (50, 10)


def test_case_list_is_frozen_official_cases():
    cases = list(fast10.case_specs())
    assert [c["case_id"] for c in cases] == CASE_IDS
    assert fast10.cases_sha256() == fast10.CASES_SHA256
    for case in cases:
        index = official.TASK_NAMES.index(case["task"])
        assert case == official.case_spec(index, case["layout_id"], 1)
        assert case["rollout_index"] == case["layout_id"]
        validate_robodojo_task(task_for(case))
    with pytest.raises(ValueError, match="group 1"):
        list(fast10.case_specs(0))


@pytest.mark.parametrize(
    "case",
    [
        official.case_spec(official.TASK_NAMES.index("build_tower"), 2, 1),
        official.case_spec(official.TASK_NAMES.index("build_tower"), 0, 0),
        official.case_spec(
            official.TASK_NAMES.index("classify_objects_by_language"), 0, 1
        ),
    ],
    ids=["wrong-layout", "wrong-group", "replaced-T1"],
)
def test_cases_outside_the_subset_are_rejected(case):
    with pytest.raises(ValueError, match="Fast"):
        validate_robodojo_task(task_for(case))


def test_native_stream_catalog_is_the_ten_cases_in_group_one():
    tasks = RoboDojoBenchmark().load_tasks({"panel": "fast10"})
    streams = [t.metadata["robotics"] for t in tasks]
    assert [s["case"]["case_id"] for s in streams] == CASE_IDS
    assert {(s["seed"], s["episode_count"], s["protocol"]) for s in streams} == {
        (1, 2, fast10.PROTOCOL)
    }
    assert [s["episode_index"] for s in streams] == [0, 1] * 5
    for options in ({"seed": 0}, {"episodes": 1}):
        with pytest.raises(ValueError):
            RoboDojoBenchmark().load_tasks({"panel": "fast10", **options})


def _prepare(tmp_path, monkeypatch, catalog, name, **selection):
    native = tmp_path / "native"
    monkeypatch.setattr(panels, "git_output", lambda *a: panels.ROBODOJO_REVISION)
    for case in catalog.case_specs():
        for layout in range(case["layout_id"] + 2):
            path = (
                native
                / "Assets/Eval_Layout/RoboDojo/arx_x5/1"
                / f"{case['runtime_task']}_{layout}.json"
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
        module = native / "task/RoboDojo/tasks" / f"{case['runtime_task']}.py"
        module.parent.mkdir(parents=True, exist_ok=True)
        module.write_text(
            "class Task:\n def reset(self):\n"
            f"  self.step_lim = {catalog.TASK_HORIZONS[case['task']]}\n"
        )
    root = tmp_path / "prepared"
    build = prepare_robodojo.prepare(
        native_checkout=native,
        eval_seed=1,
        output_root=root,
        dataset_name=name,
        output_format="jsonl",
        **selection,
    )
    return build, {"root": str(root), "dataset_name": name}


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    return _prepare(tmp_path, monkeypatch, fast10, "robodojo_fast10", fast=True)


@pytest.fixture
def official_loop(tmp_path, monkeypatch):
    return _prepare(
        tmp_path, monkeypatch, fast5x50, "robodojo_fast5x50", official_loop=True
    )


def test_prepared_fast_dataset_admits_every_case_as_a_fresh_episode(prepared):
    build, config = prepared
    panel = json.loads((build.root / "private/robodojo_panel.json").read_text())
    assert panel["panel_id"] == fast10.PROTOCOL and panel["eval_seed"] == 1
    tasks = RoboDojoBenchmark().load_tasks(config)
    rows = read_prepared("robodojo_fast10", "v1", config["root"], split="test")
    assert {t.task_id for t in tasks} == {r.task_uid for r in rows}
    expected = [adapter.expected_episode(t) for t in tasks]
    assert sorted(e["case"]["case_id"] for e in expected) == sorted(CASE_IDS)
    assert {e["case"]["layout_id"] for e in expected} == {0, 1}
    with pytest.raises(ValueError, match="case_ids"):
        RoboDojoBenchmark().load_tasks({**config, "task_indices": [0]})
    (single,) = RoboDojoBenchmark().load_tasks(
        {**config, "case_ids": ["classify_objects__standard__g1__l1"]}
    )
    assert single.metadata["robotics"]["case"]["layout_id"] == 1
    for bad in (["build_tower__standard__g1__l2"], [], "build_tower__standard__g1__l0"):
        with pytest.raises(ValueError, match="case_ids"):
            RoboDojoBenchmark().load_tasks({**config, "case_ids": bad})


def test_layout_one_is_only_its_own_slot(prepared):
    _, config = prepared
    task = next(
        t
        for t in RoboDojoBenchmark().load_tasks(config)
        if t.metadata["robotics"]["case"]["layout_id"] == 1
    )
    raw = copy.deepcopy(task.metadata["robotics"])
    raw["case"]["rollout_index"] = 0
    with pytest.raises(ValueError):
        adapter.expected_episode(SimpleNamespace(metadata={"robotics": raw}))


def test_panel_without_t10_is_refused(prepared):
    build, config = prepared
    path = build.root / "private/robodojo_panel.json"
    panel = json.loads(path.read_text())
    panel["cases"] = [c for c in panel["cases"] if c["task"] != "cover_blocks"]
    panel["panel_sha256"] = panels.canonical_sha256(
        {k: v for k, v in panel.items() if k != "panel_sha256"}
    )
    path.write_text(json.dumps(panel))
    with pytest.raises(ValueError, match="all prepared cases"):
        RoboDojoBenchmark().load_tasks(config)


def _apollo_plan(
    build,
    case,
    *,
    timeout,
    cursor,
    replan=10,
    rollouts=2,
    profile_id="robodojo_fast10_v1",
):
    """Plan one case with Apollo's public planner and the packaged Fast profile."""
    from alphaapollo.domains.robotics.planning.profile import (
        RobotEvaluationProfile,
        RobotSuiteProfile,
    )
    from alphaapollo.workflows.config import DatasetConfig
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import build_robotics_episode_plan

    profile = RobotEvaluationProfile(
        profile_id=profile_id,
        authority_revision="constructed",
        benchmark="robodojo",
        benchmark_revision=panels.ROBODOJO_REVISION,
        rollouts_per_task=rollouts,
        numpy_seed=0,
        simulator_seed=1,
        simulator_seed_scope="episode",
        camera_height=480,
        camera_width=640,
        settling_action=(0.0,) * 14,
        settling_steps=0,
        prediction_horizon=50,
        replan_steps=replan,
        invalid_episode_retries=0,
        initial_state_selection="rollout_index",
        success_metric="backend_task_success",
        episode_timeout_s=timeout,
        suites=(RobotSuiteProfile("robodojo", task_count=42, policy_horizon=1100),),
    )
    command = ["launcher"] + (["--resume-layout-cursor", str(cursor)] if cursor else [])
    config = SimpleNamespace(
        dataset=DatasetConfig(
            path=build.public_splits["test"],
            format="jsonl",
            split="test",
            input_key="statement",
            id_key="task_uid",
            metadata_keys=("domain", "group_id"),
            task_payload_path=build.private_splits["test"],
            task_payload_envelope="robot_task",
        ),
        evaluation_profile=profile,
        environment=SimpleNamespace(
            options={
                "backend": {"type": "robodojo", "options": {"worker_command": command}}
            }
        ),
        execution=SimpleNamespace(
            scope="diagnostic",
            run_id="constructed",
            coverage=SimpleNamespace(
                suites=("robodojo",),
                rollouts=(case["rollout_index"],),
                tasks=(f"robodojo:{case['replica_id']}:{case['task']}",),
            ),
        ),
    )
    (episode,) = build_robotics_episode_plan(
        config, load_prepared_inputs(config), driver_identity="constructed"
    )
    return episode.to_dict()


@pytest.mark.parametrize("layout", [0, 1])
def test_apollo_plan_pairs_with_each_case_and_clock(prepared, layout):
    build, config = prepared
    task = next(
        t
        for t in RoboDojoBenchmark().load_tasks(config)
        if t.metadata["robotics"]["case"]["case_id"]
        == f"build_tower__standard__g1__l{layout}"
    )
    expected = adapter.expected_episode(task)
    episode = _apollo_plan(build, expected["case"], timeout=6000, cursor=layout)
    worker.check_episode(expected, episode, "agent")
    worker.check_episode(expected, episode, "direct")
    untimed = _apollo_plan(build, expected["case"], timeout=None, cursor=layout)
    worker.check_episode(expected, untimed, "direct")
    # A model-free replay has no model time, so it may run without the Fast clock.
    worker.check_episode(expected, episode, "replay")
    worker.check_episode(expected, untimed, "replay")
    with pytest.raises(ValueError, match="episode_timeout_s"):
        worker.check_episode(expected, untimed, "agent")
    with pytest.raises(ValueError, match="episode_timeout_s"):
        worker.check_episode(expected, {**untimed, "episode_timeout_s": 7200}, "replay")
    # The official client's whole-chunk loop is not the Fast protocol.
    with pytest.raises(ValueError, match="replan_steps"):
        worker.check_episode(expected, {**episode, "replan_steps": 50}, "direct")
    episode["initial_state_index"] = 1 - layout
    with pytest.raises(ValueError, match="initial_state_index"):
        worker.check_episode(expected, episode, "agent")


def _evidence(case, layout_id):
    identity = {"case_id": case["case_id"], "layout_id": layout_id}
    metadata = dict(eval_seed=1, layout_id=layout_id, evaluation_case=identity)
    return {"reset": {"info": {"native_reset": {"metadata": metadata}}}}


def test_reset_evidence_must_show_the_exact_case_layout(prepared):
    _, config = prepared
    for task in RoboDojoBenchmark().load_tasks(config):
        expected = adapter.expected_episode(task)
        case = expected["case"]
        worker.check_robodojo_reset(expected, _evidence(case, case["layout_id"]))
        with pytest.raises(ValueError, match="layout_id"):
            worker.check_robodojo_reset(
                expected, _evidence(case, case["layout_id"] + 1)
            )
        with pytest.raises(ValueError, match="native reset"):
            worker.check_robodojo_reset(expected, {"reset": None})


def test_direct_scorer_rejects_a_replacement_layout():
    case = next(fast10.case_specs())
    episode = {"protocol": fast10.PROTOCOL, "case": case}
    _validate_case_layout(episode, {"actual_case": dict(case)})
    replaced = {**case, "layout_id": 2, "reset_seed": 2}
    with pytest.raises(ValueError, match="frozen layout"):
        _validate_case_layout(episode, {"actual_case": replaced})


def test_recipe_writer_freezes_one_recipe_per_case(prepared, tmp_path):
    _, config = prepared
    method = tmp_path / "method" / "agent.yaml"
    method.parent.mkdir()
    method.write_text("# constructed method recipe")
    path = recipes.write(
        method=method,
        root=Path(config["root"]),
        dataset_name="robodojo_fast10",
        python_executable=Path(sys.executable),
        output=tmp_path / "out",
        worker_command=["launcher"],
    )
    experiment = yaml.safe_load(path.read_text())
    paths = experiment["agent"]["config"]["config_paths"]
    tasks = RoboDojoBenchmark().load_tasks(config)
    assert set(paths) == {t.task_id for t in tasks}
    for task in tasks:
        case = task.metadata["robotics"]["case"]
        recipe = yaml.safe_load(Path(paths[task.task_id]).read_text())
        assert recipe["defaults"] == ["agent", "_self_"]
        assert recipe["evaluation_profile"]["episode_timeout_s"] == 6000
        assert recipe["execution"]["coverage"]["rollouts"] == [case["rollout_index"]]
        command = recipe["environment"]["options"]["backend"]["options"][
            "worker_command"
        ]
        cursor = ["--resume-layout-cursor", "1"] if case["layout_id"] else []
        assert command == ["launcher", *cursor]
    loaded = ExperimentConfig.from_yaml(str(path))
    assert not ConfigValidator().validate(loaded)


def test_writer_command_runs_a_diana_method_that_inherits_apollo_recipes(
    prepared, tmp_path, monkeypatch, capsys
):
    """A general-baseline method recipe lives in Diana and inherits Apollo's default."""

    pytest.importorskip("alphaapollo")
    runs = recipes.apollo_run_recipes()
    if not (runs / "robodojo_default_toolset_gpt.yaml").is_file():
        pytest.skip("an AlphaApollo checkout with its RoboDojo run recipes is required")
    for name in (
        "ALPHAAPOLLO_ROBODOJO_DATASET",
        "ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT",
        "APOLLO_ROBODOJO_CHECKOUT",
        "ALPHAAPOLLO_ROBOTICS_RUN_DIR",
        "ALPHAAPOLLO_WORKSPACE_NODE",
        "ALPHAAPOLLO_WORKSPACE_PI_PACKAGE",
    ):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    monkeypatch.setenv("APOLLO_ROBODOJO_WORKER_LAUNCHER", "launcher")
    _, config = prepared
    method = recipes.GENERAL_BASELINES / "robodojo_general_vanilla_gpt.yaml"
    recipes.main(
        [
            "--method", str(method),
            "--root", config["root"],
            "--python", sys.executable,
            "--output", str(tmp_path / "out"),
        ]
    )
    path = Path(capsys.readouterr().out.strip())
    frozen = json.loads((tmp_path / "out" / "method.json").read_text())
    assert frozen["method_recipe"] == str(method)
    assert frozen["search_path"] == [str(runs)]
    assert frozen["worker_command"] == ["launcher"]
    experiment = yaml.safe_load(path.read_text())
    assert experiment["run_id"] == "robodojo_fast10_robodojo_general_vanilla_gpt"
    for case_path in experiment["agent"]["config"]["config_paths"].values():
        recipe = yaml.safe_load(Path(case_path).read_text())
        assert recipe["hydra"]["searchpath"] == [
            f"file://{recipes.GENERAL_BASELINES}",
            f"file://{runs}",
        ]
        assert recipe["defaults"] == ["robodojo_general_vanilla_gpt", "_self_"]

    # An Apollo-located method drops the duplicate search path entry.
    apollo_method = runs / "robodojo_default_toolset_gpt.yaml"
    recipes.main(
        [
            "--method", str(apollo_method),
            "--root", config["root"],
            "--python", sys.executable,
            "--output", str(tmp_path / "out_apollo"),
        ]
    )
    apollo_exp = yaml.safe_load(Path(capsys.readouterr().out.strip()).read_text())
    for case_path in apollo_exp["agent"]["config"]["config_paths"].values():
        recipe = yaml.safe_load(Path(case_path).read_text())
        assert recipe["hydra"]["searchpath"] == [f"file://{runs}"]

    # Missing or non-.yaml method files must not fall through search_path to runs/
    # or leave partial output directories behind.
    missing = tmp_path / "missing_dir" / "robodojo_default_toolset_gpt.yaml"
    with pytest.raises(FileNotFoundError):
        recipes.main(
            [
                "--method", str(missing),
                "--root", config["root"],
                "--python", sys.executable,
                "--output", str(tmp_path / "out_missing"),
            ]
        )
    assert not (tmp_path / "out_missing").exists()
    yml = tmp_path / "yml_dir" / "robodojo_default_toolset_gpt.yml"
    yml.parent.mkdir()
    yml.write_text("environment: {}\n")
    with pytest.raises(ValueError, match=r"\.yaml"):
        recipes.main(
            [
                "--method", str(yml),
                "--root", config["root"],
                "--python", sys.executable,
                "--output", str(tmp_path / "out_yml"),
            ]
        )
    assert not (tmp_path / "out_yml").exists()

    # Without an AlphaApollo checkout directory (e.g. a wheel install), self-contained
    # methods do not get a nonexistent searchpath entry.
    self_contained = tmp_path / "standalone" / "agent.yaml"
    self_contained.parent.mkdir()
    self_contained.write_text(
        "environment:\n  options:\n    backend:\n      options:\n        worker_command: [launcher]\n"
    )
    monkeypatch.setattr(recipes, "apollo_run_recipes", lambda: tmp_path / "no_runs")
    recipes.main(
        [
            "--method", str(self_contained),
            "--root", config["root"],
            "--python", sys.executable,
            "--output", str(tmp_path / "out_wheel"),
        ]
    )
    capsys.readouterr()
    wheel_meta = json.loads((tmp_path / "out_wheel" / "method.json").read_text())
    assert wheel_meta["search_path"] == []


FAST_TASKS = (
    "arrange_largest_number",
    "classify_objects",
    "build_tower",
    "fold_clothes",
    "cover_blocks",
)


def test_official_loop_catalog_is_the_official_streams_of_the_fast_tasks():
    expected = [
        official.case_spec(official.TASK_NAMES.index(task), rollout, 1)
        for task in FAST_TASKS
        for rollout in range(50)
    ]
    cases = list(fast5x50.case_specs())
    assert cases == expected
    assert len({c["case_id"] for c in cases}) == 250
    assert sum(c["variant"] == "random" for c in cases) == 50
    assert fast5x50.cases_sha256() == fast5x50.CASES_SHA256
    assert (fast5x50.PREDICTION_HORIZON, fast5x50.REPLAN_STEPS) == (50, 50)
    for case in cases:
        validate_robodojo_task(task_for(case, fast5x50.PROTOCOL))
    with pytest.raises(ValueError, match="Fast"):
        validate_robodojo_task(task_for(cases[2]))


def test_official_loop_runs_every_case_as_a_fresh_direct_episode(official_loop):
    build, config = official_loop
    tasks = RoboDojoBenchmark().load_tasks(config)
    assert len(tasks) == 250
    by_case = {t.metadata["robotics"]["case"]["case_id"]: t for t in tasks}
    expected = adapter.expected_episode(by_case["fold_clothes__random__g1__l1"])
    assert expected["case"]["rollout_index"] == 26
    episode = _apollo_plan(
        build,
        expected["case"],
        timeout=None,
        cursor=1,
        replan=50,
        rollouts=50,
        profile_id=fast5x50.PROTOCOL,
    )
    worker.check_episode(expected, episode, "direct")
    with pytest.raises(ValueError, match="Direct VLA check only"):
        worker.check_episode(expected, episode, "agent")
    with pytest.raises(ValueError, match="replan_steps"):
        worker.check_episode(expected, {**episode, "replan_steps": 10}, "direct")


def test_recipe_writer_builds_the_direct_official_loop_experiment(
    official_loop, tmp_path
):
    _, config = official_loop
    method = tmp_path / "method" / "direct.yaml"
    method.parent.mkdir()
    method.write_text("# constructed method recipe")
    arguments = dict(
        method=method,
        root=Path(config["root"]),
        dataset_name="robodojo_fast5x50",
        python_executable=Path(sys.executable),
        worker_command=["launcher"],
    )
    path = recipes.write(
        **arguments, output=tmp_path / "out", agent="apollo_direct_vla"
    )
    experiment = yaml.safe_load(path.read_text())
    assert experiment["agent"]["name"] == "apollo_direct_vla"
    assert experiment["scorer"]["name"] == "apollo_direct_vla_episode"
    paths = experiment["agent"]["config"]["config_paths"]
    assert len(paths) == 250
    task = next(
        t
        for t in RoboDojoBenchmark().load_tasks(config)
        if t.metadata["robotics"]["case"]["case_id"] == "fold_clothes__random__g1__l1"
    )
    recipe = yaml.safe_load(Path(paths[task.task_id]).read_text())
    assert "evaluation_profile" not in recipe
    assert recipe["execution"]["coverage"]["rollouts"] == [26]
    command = recipe["environment"]["options"]["backend"]["options"]["worker_command"]
    assert command == ["launcher"]  # The preceding native reset supplies this cursor.
    assert not ConfigValidator().validate(ExperimentConfig.from_yaml(str(path)))
    with pytest.raises(ValueError, match="cannot run"):
        recipes.write(**arguments, output=tmp_path / "agent")
    # A stream's rollouts are sequential: concurrency is refused before any episode.
    experiment.update(
        max_concurrent=2,
        agent={
            **experiment["agent"],
            "config": {
                **experiment["agent"]["config"],
                "gpu_slots": {"gpus": [0], "per_gpu": 2, "worker_port_base": 9000},
            },
        },
    )
    path.write_text(yaml.safe_dump(experiment, sort_keys=False))
    errors = ConfigValidator().validate(ExperimentConfig.from_yaml(str(path)))
    assert any(
        f"{fast5x50.PROTOCOL} runs each stream in catalog order" in e for e in errors
    )


def test_official_rollouts_carry_the_selected_layout_between_workers(
    official_loop, tmp_path, monkeypatch
):
    from alphadiana.integrations.apollo.robodojo_layouts import apply_official_cursor

    _, config = official_loop
    catalog = RoboDojoBenchmark().load_tasks(config)
    by_id = {task.metadata["robotics"]["case"]["case_id"]: task for task in catalog}
    assert list(by_id) == [case["case_id"] for case in fast5x50.case_specs()]
    cases = [
        by_id[f"fold_clothes__{variant}__g1__l{nominal}"]
        for variant, nominal in [("standard", 0), ("standard", 1), ("random", 0)]
    ]
    recipe = tmp_path / "method.yaml"
    recipe.write_text("method: direct\n")
    agent = adapter.ApolloDirectVLAAgent()
    agent.setup(
        {
            "config_paths": {task.task_id: str(recipe) for task in cases},
            "python_executable": sys.executable,
            "timeout": 5,
        }
    )
    starts = []
    resets = {}

    def native(argv, **kwargs):
        request = json.loads(Path(argv[-1]).read_text())
        expected = request["expected"]
        case, cursor = expected["case"], request["layout_cursor"]
        options = {"worker_command": ["launcher"]}
        mapping = {"environment": {"options": {"backend": {"options": options}}}}
        # Older generated recipes contain the nominal cursor; admission replaces it.
        if case["layout_id"]:
            options["worker_command"] += [
                "--resume-layout-cursor",
                str(case["layout_id"]),
            ]
        apply_official_cursor(mapping, case, cursor)
        starts.append(options["worker_command"])
        actual = cursor + int(case["variant"] == "standard" and case["layout_id"] == 0)
        identity = {
            **case,
            "panel_sha256": expected["panel_sha256"],
            "layout_id": actual,
            "reset_seed": actual,
        }
        resets[case["case_id"]] = {
            "reset": {
                "info": {
                    "native_reset": {
                        "metadata": {
                            "layout_id": actual,
                            "eval_seed": case["eval_seed"],
                            "rollout_index": case["rollout_index"],
                            "evaluation_case": identity,
                            "layout_selection": "native_harness",
                        }
                    }
                }
            }
        }

    def readback(task, root, *, driver, on_official_reset):
        case_id = task.metadata["robotics"]["case"]["case_id"]
        on_official_reset(resets[case_id])
        return SimpleNamespace(
            evidence=resets[case_id],
            projection=SimpleNamespace(
                correct=False, episode_id="ep", terminal_reason="done"
            ),
            record=SimpleNamespace(metrics_evidence_status="incomplete"),
        ), "digest"

    monkeypatch.setattr(adapter, "run_native", native)
    monkeypatch.setattr(adapter, "verified_episode", readback)
    layouts = []
    for index, task in enumerate(cases):
        task.metadata.update(
            _lifecycle_path=str(tmp_path / "run/lifecycle/task.jsonl"),
            execution_id=f"case{index}",
        )
        layouts.append(agent.solve(task).metadata["robodojo_layout"])
    assert layouts == [
        {"cursor": 0, "selected": 1},
        {"cursor": 2, "selected": 2},
        {"cursor": 0, "selected": 0},
    ]
    assert starts == [
        ["launcher"],
        ["launcher", "--resume-layout-cursor", "2"],
        ["launcher"],
    ]
    cases[1].metadata["execution_id"] = "duplicate"
    with pytest.raises(ValueError, match="preceding rollout"):
        agent.solve(cases[1])
    assert len(starts) == 3


def test_official_stream_refuses_an_unverified_predecessor():
    from alphadiana.integrations.apollo.robodojo_layouts import OfficialLayoutStreams

    streams = OfficialLayoutStreams()
    first, second, *_ = fast5x50.case_specs()
    expected = {"case": first, "panel_sha256": "a" * 64}
    cursor = streams.begin(expected)
    with pytest.raises(ValueError, match="Missing official native reset"):
        streams.advance(expected, cursor, {})
    with pytest.raises(ValueError, match="preceding rollout"):
        streams.begin({**expected, "case": second})
