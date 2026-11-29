"""Facade identity, acyclic layout, and seam contracts for apollo.robotics."""

from __future__ import annotations

import ast
import graphlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.integrations import apollo as apollo_pkg
from alphadiana.integrations.apollo import robotics as facade
from alphadiana.harness.apollo.robotics import (
    agent as split_agent,
    config as split_config,
    evidence as split_evidence,
    lifecycle as split_worker,
)

from alphadiana.scorer import robotics as split_scoring
from alphadiana.results.inspection import robotics as split_summary

FACADE_PATH = Path(facade.__file__).resolve()
INTERNAL_DIR = Path(split_agent.__file__).parent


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


def test_runtime_imports_do_not_load_the_published_facade() -> None:
    modules = {p.stem: p for p in sorted(INTERNAL_DIR.glob("*.py"))}
    deps = {name: set() for name in modules}
    for name, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert node.module != "alphadiana.integrations.apollo.robotics"
        # Function-local imports defer the worker/gate relationship until use.
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                target = (node.module or "__init__").split(".", 1)[0]
                if target in modules:
                    deps[name].add(target)
    assert set(graphlib.TopologicalSorter(deps).static_order()) == set(modules)


def test_runtime_worker_path_and_companion_owner() -> None:
    assert split_agent._WORKER_SCRIPT == INTERNAL_DIR / "worker.py"
    assert split_scoring.__name__ == "alphadiana.scorer.robotics"
    assert split_summary.__name__ == "alphadiana.results.inspection.robotics"
    assert "integrations" not in INTERNAL_DIR.parts[-4:]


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


def test_published_runtime_modules_keep_canonical_identity():
    import importlib

    for old, current in (
        ("robot_pi", "robot_pi"),
        ("direct_vla", "direct_vla"),
        ("robotics_worker", "worker"),
    ):
        legacy = importlib.import_module("alphadiana.integrations.apollo." + old)
        canonical = importlib.import_module("alphadiana.harness.apollo.robotics." + current)
        assert legacy is canonical
