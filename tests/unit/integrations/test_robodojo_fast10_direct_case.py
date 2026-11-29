"""A Fast case recipe of AlphaApollo's Direct VLA method loads as a one-episode run."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from alphadiana.integrations.apollo import robodojo_fast10 as recipes

pytest.importorskip("alphaapollo")
from alphaapollo.workflows.config import compose_config_mapping  # noqa: E402
from alphaapollo.workflows.robotics import load_configured_robotics  # noqa: E402

RUNS = recipes.apollo_run_recipes()
METHOD = RUNS / "robodojo_fast10_direct.yaml"
TASK = {
    "case": {
        "case_id": "fold_clothes__standard__g1__l0",
        "layout_id": 0,
        "rollout_index": 0,
    },
    "task_index": 3,
    "task_name": "fold_clothes",
}


@pytest.fixture
def direct_env(monkeypatch, tmp_path):
    if not METHOD.is_file():
        pytest.skip("an AlphaApollo checkout with its RoboDojo run recipes is required")
    for name in (
        "ALPHAAPOLLO_ROBODOJO_DATASET",
        "ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT",
        "ALPHAAPOLLO_ROBOTICS_RUN_DIR",
        "APOLLO_ROBODOJO_CHECKOUT",
        "APOLLO_ROBODOJO_WORKER_LAUNCHER",
        "APOLLO_ROBODOJO_POLICY_LAUNCHER",
        "APOLLO_ROBODOJO_CHECKPOINT",
    ):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    monkeypatch.setenv("APOLLO_ROBODOJO_CHECKPOINT_SHA256", "a" * 64)
    return tmp_path


def test_direct_method_case_recipe_loads_as_one_serial_episode(direct_env):
    head = direct_env / "head.yaml"
    head.write_text(yaml.safe_dump(recipes.method_head(METHOD, [RUNS])))
    method = compose_config_mapping(head)
    # The harness method bounds a parallel task stream; a case runs one episode alone.
    assert method["execution"]["task_timeout_s"] is not None
    assert method["execution"]["concurrency"] > 1
    command = method["environment"]["options"]["backend"]["options"]["worker_command"]
    overrides = recipes.serial_execution(method["execution"])
    assert overrides == {"task_timeout_s": None}
    path = direct_env / "case.yaml"
    unchanged = recipes.case_recipe(
        METHOD, TASK, command, clock=False, search_path=[RUNS]
    )
    path.write_text(yaml.safe_dump(unchanged))
    with pytest.raises(
        Exception, match="task_timeout_s requires execution.concurrency>1"
    ):
        load_configured_robotics(Path(path))
    recipe = recipes.case_recipe(
        METHOD, TASK, command, clock=False, search_path=[RUNS], execution=overrides
    )
    path.write_text(yaml.safe_dump(recipe))
    execution = load_configured_robotics(Path(path)).execution
    assert execution.concurrency == 1
    assert execution.task_timeout_s is None
    assert execution.worker_timeout_s is None
    assert execution.engine == "harness"
    assert execution.coverage.tasks == ("robodojo:3:fold_clothes",)
    assert execution.coverage.rollouts == (0,)


def test_serial_execution_leaves_serial_methods_unchanged():
    assert recipes.serial_execution({"concurrency": 1, "run_id": "x"}) == {}
    assert recipes.serial_execution(
        {
            "parallel_unit": "episode",
            "episode_assignment": "shuffled",
            "worker_timeout_s": 60,
        }
    ) == {
        "worker_timeout_s": None,
        "parallel_unit": "task",
        "episode_assignment": "contiguous",
    }
