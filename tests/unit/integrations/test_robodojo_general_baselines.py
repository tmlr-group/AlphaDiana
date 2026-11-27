"""General RoboDojo baselines: Diana's method recipes are the defaults minus our method.

The Vanilla model and Pi coding agent recipes inherit AlphaApollo's default recipes.
They may differ from the default only in the tools granted and the prompt sections;
everything else (model, thinking, image window, compaction, clocks, calibration,
execution) is the default's.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from alphadiana.data_preprocess.robotics.protocols import robodojo_fast10 as fast10
from alphadiana.integrations.apollo import robodojo_fast10 as recipes

pytest.importorskip("alphaapollo")
from alphaapollo.domains.robotics.tools import default_toolset as dt  # noqa: E402
from alphaapollo.workflows.config import compose_config_mapping  # noqa: E402

RUNS = recipes.apollo_run_recipes()
BASELINES = recipes.GENERAL_BASELINES
GENERAL = "robodojo_general_v1_2_4"
ROBOT_TOOLS = ["observe", "locate", "move", "grasp", "release", "wait", "finish"]
# (baseline recipe, the AlphaApollo default it is compared with, keys it may change)
PI_CODING = {"execution.run_id", "driver.options.toolset"}
VANILLA = {
    *PI_CODING,
    "runtimes.robot_agent.options.tools",
    "driver.options.workspace",
}
PAIRS = [
    ("robodojo_general_vanilla_gpt", "robodojo_default_toolset_gpt", VANILLA),
    ("robodojo_general_pi_coding_gpt", "robodojo_default_toolset_gpt", PI_CODING),
    ("robodojo_general_vanilla", "robodojo_default_toolset", VANILLA),
    ("robodojo_general_pi_coding", "robodojo_default_toolset", PI_CODING),
]
SHARED_SECTIONS = ["Robot and scene", "Work from evidence", "Locate", "Recover", "Finish"]
GENERAL_WORKSPACE = """Workspace and programs
- The working directory is /workspace. You can write only under notes/ and
  scripts/. There is no network.
- Use read to examine files instead of cat or sed. Use write only for new files or
  complete rewrites. Use edit for targeted changes.
- Use bash for file operations like ls, grep and find, and to run programs. Run a
  short program in the same call, without a file:
    python - <<'EOF'
    from robot import move, grasp
    ...
    EOF
  Save a program under scripts/ only when you will run it again.
- In a program, `from robot import observe, locate, move, grasp, release, wait`
  gives functions with the same keyword arguments as the tools of the same names.
  Each returns the tool's result as a dict, for example r["stop_reason"],
  r["arms"]["left"]["pose"], r["arms"]["left"]["opening_m"] and, after grasp,
  r["arms"]["left"]["contact"]. The module also has above(point, height),
  distance(a, b) and top_down_pose(point, yaw). numpy and scipy are installed.
  Every call uses control steps and time exactly as the tool does.
- A program sees numbers, not images. When it returns you get what it printed and
  the newest camera images.
- A program is stopped after the first grasp without contact or the first move that
  ends unreachable or stalled more than 1.5 cm from its target."""


@pytest.fixture
def compose(monkeypatch, tmp_path):
    if not (RUNS / "robodojo_default_toolset_gpt.yaml").is_file():
        pytest.skip("an AlphaApollo checkout with its RoboDojo run recipes is required")
    audit = tmp_path / "alphaapollo_pi_audit_dir"
    audit.mkdir(mode=0o700, exist_ok=True)
    (tmp_path / "alphaapollo_workspace_pi_package").mkdir(exist_ok=True)
    for name in (
        "ALPHAAPOLLO_ROBODOJO_DATASET",
        "ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT",
        "APOLLO_ROBODOJO_CHECKOUT",
        "APOLLO_ROBODOJO_WORKER_LAUNCHER",
        "ALPHAAPOLLO_ROBOTICS_RUN_DIR",
        "ALPHAAPOLLO_WORKSPACE_NODE",
        "ALPHAAPOLLO_WORKSPACE_PI_PACKAGE",
        "ALPHAAPOLLO_PI_AUDIT_DIR",
    ):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))

    def compose(path: Path) -> dict:
        # The way the Fast writer composes a method: from a head with its search path.
        head = tmp_path / "heads" / f"head_{path.stem}.yaml"
        head.parent.mkdir(exist_ok=True)
        head.write_text(yaml.safe_dump(recipes.method_head(path, [RUNS])))
        return compose_config_mapping(head)

    return compose


def _equal(left, right) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return set(left) == set(right) and all(_equal(left[k], right[k]) for k in left)
    if isinstance(left, (list, tuple)):
        return len(left) == len(right) and all(
            _equal(a, b) for a, b in zip(left, right, strict=True)
        )
    return left == right


def _changed(base, other, prefix=""):
    paths = set()
    for key in sorted(set(base) | set(other)):
        path = f"{prefix}{key}"
        if key not in base or key not in other:
            paths.add(path)
        elif isinstance(base[key], dict) and isinstance(other[key], dict):
            paths |= _changed(base[key], other[key], f"{path}.")
        elif not _equal(base[key], other[key]):
            paths.add(path)
    return paths


def _sections(prompt: str) -> dict[str, str]:
    opening, *rest = prompt.split("\n\n## ")
    return {"": opening} | {part.split("\n", 1)[0]: part for part in rest}


def test_every_baseline_recipe_is_tested():
    assert sorted(p.stem for p in BASELINES.glob("*.yaml")) == sorted(p[0] for p in PAIRS)


@pytest.mark.parametrize(("name", "default", "changes"), PAIRS)
def test_baseline_differs_from_the_default_only_in_tools_and_prompt(
    compose, name, default, changes
):
    p1 = compose(RUNS / f"{default}.yaml")
    raw = compose(BASELINES / f"{name}.yaml")
    assert _changed(p1, raw) == changes
    assert p1["driver"]["options"]["toolset"] == dt.DEFAULT_TOOLSET_ID
    options = raw["driver"]["options"]
    assert options["toolset"] == GENERAL
    tools = raw["runtimes"]["robot_agent"]["options"]["tools"]
    if "driver.options.workspace" in changes:
        assert tools == ROBOT_TOOLS and options["workspace"] is None
    else:
        assert tools == [*ROBOT_TOOLS, "read", "bash", "edit", "write"]
        assert options["workspace"]["robot_cli"]["max_actions_per_call"] == 32
    assert raw["execution"]["run_id"] != p1["execution"]["run_id"]


@pytest.mark.parametrize(("name", "default", "changes"), PAIRS)
def test_baseline_validates_and_resolves_like_the_default_in_apollo(
    compose, monkeypatch, name, default, changes
):
    if GENERAL not in dt.TOOLSET_IDS:
        pytest.skip(f"AlphaApollo without the {GENERAL} toolset")
    from alphaapollo.workflows.robotics import (
        parse_robotics_run_config,
        validate_composition_config,
    )
    from alphaapollo.workflows.setup.robotics import methods, robodojo
    from alphaapollo.workflows.setup.robotics._methods import workspace

    monkeypatch.setattr(workspace, "PiFileTools", lambda node, package: None)
    monkeypatch.setattr(
        workspace,
        "workspace_interface_sha256",
        lambda tool_ids, *args, **kwargs: {"tools": list(tool_ids), **kwargs},
    )

    def resolve(path: Path):
        config = parse_robotics_run_config(compose(path))
        validate_composition_config(config)
        _, _, spec = robodojo.validate_config(config)
        identity = dict(
            methods._agent_method_identity(
                config, spec=spec, pi_configured_default=False, pi_runner_version=None
            )
        )
        return spec, identity

    p1_spec, p1_id = resolve(RUNS / f"{default}.yaml")
    base_spec, base_id = resolve(BASELINES / f"{name}.yaml")
    vanilla = "driver.options.workspace" in changes
    expected_id_changes = {"system_prompt_digest", "toolset.toolset", "toolset.sha256"}
    if vanilla:
        expected_id_changes |= {"toolset.general_tools", "workspace"}
        assert base_spec.capabilities.runtime_tool_ids == tuple(ROBOT_TOOLS)
        assert base_spec.workspace is None
    else:
        assert base_spec.capabilities.runtime_tool_ids == p1_spec.capabilities.runtime_tool_ids
        assert base_spec.workspace == p1_spec.workspace
    assert _changed(p1_id, base_id) == expected_id_changes
    assert base_spec.system_prompt == dt.system_prompt(GENERAL, general_tools=not vanilla)


@pytest.mark.parametrize("general_tools", [False, True])
def test_baseline_toolset_is_p1_without_our_workflow(general_tools):
    if GENERAL not in dt.TOOLSET_IDS:
        pytest.skip(f"AlphaApollo without the {GENERAL} toolset")
    # The seven robot tools, their descriptions and execution are P1's.
    assert dt.TOOL_IDS_BY_TOOLSET[GENERAL] == dt.TOOL_IDS_BY_TOOLSET[dt.DEFAULT_TOOLSET_ID]
    assert dt.REQUIRED_TOOL_IDS_BY_TOOLSET[GENERAL] == ()
    assert dt.SPECS_BY_TOOLSET[GENERAL] == dt.SPECS_BY_TOOLSET[dt.DEFAULT_TOOLSET_ID]
    assert dt.toolset_behavior(GENERAL) == dt.toolset_behavior(dt.DEFAULT_TOOLSET_ID)
    assert GENERAL in dt.PROGRAM_STOP_TOOLSET_IDS
    assert GENERAL not in dt.SINGLE_VIEW_TOOLSET_IDS and GENERAL not in dt.VLA_TOOLSET_IDS
    with pytest.raises(ValueError, match="has no skills"):
        dt.system_prompt(GENERAL, skills=[("pick_and_place", "Pick and place.")])
    p1 = _sections(dt.system_prompt(dt.DEFAULT_TOOLSET_ID, general_tools=general_tools))
    prompt = _sections(dt.system_prompt(GENERAL, general_tools=general_tools))
    workspace = ["Workspace and programs"] if general_tools else []
    assert list(prompt) == ["", *SHARED_SECTIONS[:3], *workspace, *SHARED_SECTIONS[3:]]
    assert "Pick, carry, place" in p1 and "Skills" not in prompt
    for name in ["", *SHARED_SECTIONS]:
        assert prompt[name] == p1[name], name
    if general_tools:
        # Exact workspace mechanics: P1's section minus the workflow advice.
        assert prompt["Workspace and programs"] == GENERAL_WORKSPACE


@pytest.mark.parametrize("name", [p[0] for p in PAIRS])
def test_case_recipe_inherits_the_baseline_through_the_search_path(compose, tmp_path, name):
    method = BASELINES / f"{name}.yaml"
    case = next(fast10.case_specs())
    task = {
        "case": {**case, "layout_id": 1},
        "protocol": fast10.PROTOCOL,
        "task_index": 0,
        "task_name": case["task"],
    }
    recipe = recipes.case_recipe(method, task, ["launcher"], search_path=[RUNS])
    assert recipe["hydra"]["searchpath"] == [f"file://{BASELINES}", f"file://{RUNS}"]
    path = tmp_path / "case.yaml"
    path.write_text(yaml.safe_dump(recipe))
    composed = compose_config_mapping(path)
    base = compose(method)
    assert _changed(base, composed) == {
        "environment.options.backend.options.worker_command",
        "execution.run_id",
        "execution.coverage.tasks",
        "execution.coverage.rollouts",
    }
    assert composed["driver"]["options"]["toolset"] == GENERAL
    command = composed["environment"]["options"]["backend"]["options"]["worker_command"]
    assert command == ["launcher", "--resume-layout-cursor", "1"]
