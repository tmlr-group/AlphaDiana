"""Facade identity, acyclic layout, and seam contracts for apollo.robotics."""

from __future__ import annotations

import ast
import graphlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.integrations import apollo as apollo_pkg
from alphadiana.integrations.apollo import robotics as facade
from alphadiana.integrations.apollo._robotics import (
    agent as split_agent,
    config as split_config,
    evidence as split_evidence,
    scoring as split_scoring,
    summary as split_summary,
    worker as split_worker,
)

FACADE_PATH = Path(facade.__file__).resolve()
INTERNAL_DIR = FACADE_PATH.with_name("_robotics")


def test_robotics_facade_reexports_split_implementations() -> None:
    expected_bindings = {
        "ApolloRoboticsAgent": split_agent.ApolloRoboticsAgent,
        "ApolloDirectVLAAgent": split_agent.ApolloDirectVLAAgent,
        "ApolloRoboticsReplayAgent": split_agent.ApolloRoboticsReplayAgent,
        "ApolloRoboticsScorer": split_scoring.ApolloRoboticsScorer,
        "ApolloDirectVLAScorer": split_scoring.ApolloDirectVLAScorer,
        "ApolloRoboticsReplayScorer": split_scoring.ApolloRoboticsReplayScorer,
        "unscored_score": split_scoring.unscored_score,
        "DEFAULT_TIMEOUT_S": split_config.DEFAULT_TIMEOUT_S,
        "DEFAULT_PLANNER_FREE_TIMEOUT_S": split_config.DEFAULT_PLANNER_FREE_TIMEOUT_S,
        "TERMINATE_GRACE_S": split_config.TERMINATE_GRACE_S,
        "validate_config": split_config.validate_config,
        "expected_episode": split_evidence.expected_episode,
        "verified_episode": split_evidence.verified_episode,
        "EpisodeIdentityError": split_evidence.EpisodeIdentityError,
        "OfficialExclusionEvidence": split_evidence.OfficialExclusionEvidence,
        "_official_exclusion": split_evidence._official_exclusion,
        "ApolloRoboticsProtocolError": split_worker.ApolloRoboticsProtocolError,
        "ApolloRoboticsExecutionError": split_worker.ApolloRoboticsExecutionError,
        "_Worker": split_worker._Worker,
        "ROBOTICS_OUTCOMES": split_summary.ROBOTICS_OUTCOMES,
        "robotics_attempts": split_summary.robotics_attempts,
        "robotics_summary": split_summary.robotics_summary,
    }
    for name, target in expected_bindings.items():
        assert getattr(facade, name) is target, name

    for name in facade.__all__:
        assert hasattr(facade, name), name

    assert apollo_pkg.ApolloRoboticsAgent is split_agent.ApolloRoboticsAgent
    assert apollo_pkg.ApolloRoboticsScorer is split_scoring.ApolloRoboticsScorer
    assert (
        apollo_pkg.ApolloRoboticsExecutionError
        is split_worker.ApolloRoboticsExecutionError
    )


def test_internal_robotics_package_is_strict_acyclic_dag() -> None:
    modules = {p.stem: p for p in sorted(INTERNAL_DIR.glob("*.py"))}
    assert {
        "__init__",
        "agent",
        "config",
        "evidence",
        "scoring",
        "summary",
        "worker",
    } <= set(modules)

    deps: dict[str, set[str]] = {name: set() for name in modules}
    for name, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level == 2 and mod == "robotics":
                    raise AssertionError(
                        f"{name}.py must not import facade robotics.py"
                    )
                if (
                    node.level == 2
                    and mod == ""
                    and any(alias.name == "robotics" for alias in node.names)
                ):
                    raise AssertionError(
                        f"{name}.py must not import facade robotics.py"
                    )
                if mod.endswith("apollo.robotics"):
                    raise AssertionError(f"{name}.py must not import facade {mod!r}")
                if node.level == 1:
                    if mod == "":
                        for alias in node.names:
                            if alias.name in modules:
                                deps[name].add(alias.name)
                            elif name != "__init__":
                                deps[name].add("__init__")
                    else:
                        target = mod.split(".", 1)[0]
                        if target in modules:
                            deps[name].add(target)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.endswith("apollo.robotics"):
                        raise AssertionError(
                            f"{name}.py must not import facade {alias.name!r}"
                        )

    order = list(graphlib.TopologicalSorter(deps).static_order())
    assert set(order) == set(modules)


def test_split_module_line_budgets() -> None:
    facade_lines = len(FACADE_PATH.read_text(encoding="utf-8").splitlines())
    assert facade_lines < 250, f"robotics.py grew to {facade_lines} LOC"
    for path in sorted(INTERNAL_DIR.glob("*.py")):
        loc = len(path.read_text(encoding="utf-8").splitlines())
        assert loc < 450, f"{path.name} grew to {loc} LOC"


def test_facade_monkeypatch_seams_reach_split_implementations(monkeypatch) -> None:
    seen: list[str] = []

    monkeypatch.setattr(
        facade, "expected_episode", lambda task: {"benchmark": "robodojo"}
    )
    monkeypatch.setattr(
        facade,
        "verified_episode",
        lambda task, root, *, driver="agent": (
            SimpleNamespace(projection=SimpleNamespace(correct=True)),
            "digest",
        ),
    )
    monkeypatch.setattr(facade, "run_native", lambda *a, **k: seen.append("run_native"))

    assert split_worker._evidence_at_kill(SimpleNamespace(), Path("/x"), "agent") == {
        "valid": True,
        "native_success": True,
    }

    agent = facade.ApolloRoboticsAgent()
    agent.config = {"timeout": 10}
    agent._run_worker(
        ["python"], directory=Path("/tmp"), environment={}, response=SimpleNamespace()
    )
    assert seen == ["run_native"]

    scorer = facade.ApolloRoboticsScorer()
    scorer.validate_task(SimpleNamespace())

    with pytest.raises(ValueError, match="differs"):
        response = SimpleNamespace(
            answer=False,
            finish_reason="",
            response_json={"run_manifest_digest": "digest", "episode_id": "ep"},
        )
        scorer._score(SimpleNamespace(), response, Path("/x"))
