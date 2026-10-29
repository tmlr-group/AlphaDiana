"""Opt-in exported math packs through real containers, scoring and replay."""

import json
import os
import subprocess
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest

from alphadiana.benchmarks.math_optimization.benchmark import MathOptimizationBenchmark
from alphadiana.benchmarks.math_optimization.pack import materialize
from alphadiana.benchmarks.math_optimization.scorer import MathOptimizationScorer
from alphadiana.harness._internal.container_agent_runtime import (
    TerminalBench2InContainerMixin,
)
from alphadiana.harness.base import AgentResponse

pytestmark = pytest.mark.skipif(
    os.environ.get("ALPHADIANA_TEST_MATH_CONTAINER") != "1",
    reason="requires a real Linux Docker or rootless Podman runtime",
)

# Constructed software fixtures, not model-generated solutions. The routing
# baseline reaches every goal independently and deliberately ignores collisions.
MESH_SOLVER = "print('{\"added_points\": []}')\n"
ROUTING_SOLVER = """import json
import sys
from collections import deque

case = json.load(sys.stdin)
walls = {tuple(cell) for cell in case["obstacles"]}
moves = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0)}
paths = []
for robot in case["agents"]:
    start, goal = tuple(robot["start"]), tuple(robot["goal"])
    parents = {start: None}
    queue = deque([start])
    while goal not in parents:
        x, y = queue.popleft()
        for action, (dx, dy) in moves.items():
            dest = (x + dx, y + dy)
            if (0 <= dest[0] < case["width"] and 0 <= dest[1] < case["height"]
                    and dest not in walls and dest not in parents):
                parents[dest] = ((x, y), action)
                queue.append(dest)
    actions = []
    cell = goal
    while cell != start:
        cell, action = parents[cell]
        actions.append(action)
    paths.append("".join(reversed(actions)))
print(json.dumps({"paths": paths}))
"""


def _verify(owner, task, program):
    runtime = owner._prepare_runtime(task)
    try:
        owner._stage_file_into_container(
            runtime.container_id, local_path=program, remote_path="/workspace/solver.py"
        )
        result = owner._run_verifier_and_read_reward(runtime, timeout_sec=900)
        assert result.status == "ok", result.test_output
        assert result.reward is not None, result.test_output
        metrics = json.loads((runtime.logs_dir / "verifier/metrics.json").read_text())
        assert json.loads(result.reward) == metrics
        return result
    finally:
        owner._cleanup_runtime(runtime)


@pytest.mark.parametrize("task_name", ["non_obtuse_mesh", "robot_routing"])
def test_exported_pack_verification_scoring_and_replay(tmp_path, task_name):
    pytest.importorskip("scipy")
    engine = os.environ.get("ALPHADIANA_TEST_MATH_ENGINE", "podman")
    root = tmp_path / "tasks"
    materialize(root)
    task = MathOptimizationBenchmark().load_tasks(
        {"tasks_dir": str(root), "task_ids": [f"math_{task_name}"]}
    )[0]
    image = f"localhost/alphadiana-math-smoke:{uuid4().hex}"
    task.metadata.update(docker_image=image, execution_id=uuid4().hex)
    owner = TerminalBench2InContainerMixin()
    owner._setup_container_config(
        {
            "container_engine": engine,
            "podman_network": "none",
            "forward_proxy_env": False,
            "retain_verifier_snapshot": True,
            "logs_base_dir": str(tmp_path / "logs"),
        }
    )
    program = tmp_path / "solver.py"
    program.write_text(
        MESH_SOLVER if task_name == "non_obtuse_mesh" else ROUTING_SOLVER
    )
    scorer = MathOptimizationScorer()
    image_built = False
    try:
        # Build the exported Dockerfile through the production image owner.
        owner._docker_build_local_task_image(task, image)
        image_built = True
        result = _verify(owner, task, program)
        response = AgentResponse(answer=result.reward)
        score = scorer.score(task, response)
        report = score.metadata["math_optimization"]
        assert len(report["cases"]) == 3
        assert all(case["valid"] and case["metrics"] for case in report["cases"])
        assert not score.correct and score.score == 0
        assert score.metadata["optimization_score"] is None
        assert score.metadata["score_semantics"] == "completion_only"

        # Restore after the original runtime is gone; no model/agent runs here.
        replayed = scorer.rescore(
            task, response, artifacts=SimpleNamespace(path=tmp_path / "run.json")
        )
        assert replayed.metadata["replayed"] is True
        assert replayed.metadata["math_optimization"] == report

        # A fresh execution must report actual candidate failure, not reuse the
        # successful verifier report or turn missing measurements into zeros.
        invalid_task = replace(task, metadata=dict(task.metadata))
        invalid_task.metadata.pop("verifier_snapshot")
        invalid_task.metadata["execution_id"] = uuid4().hex
        program.write_text('raise RuntimeError("smoke failure")\n')
        owner._retain_verifier_snapshot = False
        invalid = _verify(owner, invalid_task, program)
        invalid_score = scorer.score(invalid_task, AgentResponse(answer=invalid.reward))
        assert not invalid_score.correct
        for case in invalid_score.metadata["math_optimization"]["cases"]:
            assert not case["valid"] and not case["completed"]
            assert case["metrics"] is None and case["error"]
    finally:
        owned_images = [image] if image_built else []
        if snapshot := task.metadata.get("verifier_snapshot"):
            owned_images.insert(0, snapshot["image_id"])
        for owned_image in owned_images:
            subprocess.run(
                [engine, "rmi", "--force", owned_image],
                check=True,
                capture_output=True,
                text=True,
            )
