"""Metric contracts, adversarial submissions, independent exported-pack smoke."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.math_optimization.evaluate import (
    grade,
    evaluate,
    loads,
    VERSION,
)
from alphadiana.benchmarks.math_optimization.scorer import MathOptimizationScorer


def grid(agents, steps=4, width=4, height=2):
    return {
        "id": "test",
        "width": width,
        "height": height,
        "max_steps": steps,
        "obstacles": [],
        "agents": [{"start": s, "goal": g} for s, g in agents],
    }


def test_swap_is_counted_without_blocking_motion():
    case = grid([([0, 0], [1, 0]), ([1, 0], [0, 0])])
    r = grade("robot_routing", case, {"paths": ["R", "L"]})
    assert r["valid"] and not r["completed"]
    assert r["metrics"] == dict(
        vertex_conflicts=0,
        edge_swaps=1,
        conflicting_robots=2,
        makespan=1,
        total_arrival_time=2,
    )


def test_goal_waits_and_unique_conflicting_robots():
    case = grid([([0, 0], [1, 0]), ([3, 0], [0, 0])], steps=4)
    r = grade("robot_routing", case, {"paths": ["R", "LLL"]})
    assert r["metrics"]["vertex_conflicts"] == 1
    assert r["metrics"]["conflicting_robots"] == 2
    assert r["metrics"]["total_arrival_time"] == 4


def test_three_robot_pair_count_and_stable_arrival():
    case = grid([([0, 1], [2, 1]), ([2, 1], [0, 1]), ([1, 0], [1, 2])], height=3)
    r = grade("robot_routing", case, {"paths": ["RR", "LL", "DD"]})
    assert r["metrics"]["vertex_conflicts"] == 3
    assert r["metrics"]["conflicting_robots"] == 3
    case = grid([([0, 0], [1, 0])])
    assert grade("robot_routing", case, {"paths": ["RLR"]})["metrics"]["makespan"] == 3


@pytest.mark.parametrize("paths", [["L"], [""], ["X"], ["RRRRR"], [], ["R", "R"]])
def test_invalid_routes_have_absent_not_zero_metrics(paths):
    r = grade("robot_routing", grid([([0, 0], [1, 0])]), {"paths": paths})
    assert not r["valid"] and r["metrics"] is None and r["error"]


def triangle():
    return {
        "id": "triangle",
        "fixed_points": [[0.0, 0.0], [1.0, 0.0], [0.2, 0.1]],
        "domain_polygon": [[0.0, 0.0], [1.0, 0.0], [0.2, 0.1]],
        "output_point_limit": 10,
    }


def test_mesh_angles_and_exact_completion():
    pytest.importorskip("scipy")
    r = grade("non_obtuse_mesh", triangle(), {"added_points": []})
    assert r["valid"] and not r["completed"]
    assert r["metrics"]["obtuse_triangles"] == 1
    assert r["metrics"]["total_angle_excess_degrees"] == pytest.approx(
        r["metrics"]["max_angle_degrees"] - 90
    )
    case = dict(triangle(), fixed_points=[[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    r = grade("non_obtuse_mesh", case, {"added_points": []})
    assert r["completed"] and r["metrics"]["max_angle_degrees"] == pytest.approx(90)


@pytest.mark.parametrize(
    "points",
    [
        [[0.0, 0.0]],
        [[0.5, 0.5]],
        [[float("nan"), 0.0]],
        [[True, 0.1]],
        [[0.2, 0.02], [0.2, 0.02]],
        [[0.2, 0.02], [0.2 + 1e-12, 0.02]],
    ],
)
def test_reject_bad_mesh_coordinates(points):
    pytest.importorskip("scipy")
    r = grade("non_obtuse_mesh", triangle(), {"added_points": points})
    assert not r["valid"] and r["metrics"] is None


def test_json_rejects_duplicate_keys_and_nonfinite():
    for raw in ['{"paths": [], "paths": []}', '{"n": NaN}', '{"n": Infinity}']:
        with pytest.raises(ValueError):
            loads(raw)


def test_candidate_execution_and_failure(tmp_path):
    program = tmp_path / "solver.py"
    program.write_text(
        'import json,sys\njson.load(sys.stdin)\nprint(json.dumps({"paths":["R"]}))\n'
    )
    case = grid([([0, 0], [1, 0])])
    report = evaluate("robot_routing", [case], program)
    assert report["completed"]
    program.write_text('raise RuntimeError("broken")')
    result = evaluate("robot_routing", [case], program)["cases"][0]
    assert not result["valid"] and result["metrics"] is None


def test_scorer_preserves_metrics_without_optimization_scalar():
    r = grade("robot_routing", grid([([0, 0], [1, 0])]), {"paths": ["R"]})
    report = {
        "schema_version": VERSION,
        "task": "robot_routing",
        "cases": [r],
        "completed": True,
    }
    task = SimpleNamespace(
        metadata={"math_manifest": {"task": "robot_routing", "case_ids": ["test"]}}
    )
    score = MathOptimizationScorer().score(
        task, SimpleNamespace(answer=json.dumps(report))
    )
    assert score.correct and score.metadata["optimization_score"] is None
    assert score.metadata["math_optimization"] == report
    report["cases"][0]["metrics"]["edge_swaps"] = 1
    with pytest.raises(ValueError, match="completion"):
        MathOptimizationScorer().score(task, SimpleNamespace(answer=json.dumps(report)))


def test_missing_report_is_not_a_measured_failure():
    with pytest.raises(ValueError, match="no metrics"):
        MathOptimizationScorer().score(None, SimpleNamespace(answer=None))


@pytest.mark.parametrize("as_string", [False, True])
def test_returned_task_ids_can_select_exported_tasks(tmp_path, as_string):
    pytest.importorskip("scipy")
    from alphadiana.benchmarks.math_optimization.benchmark import (
        MathOptimizationBenchmark,
    )
    from alphadiana.benchmarks.math_optimization.pack import materialize

    root = tmp_path / "tasks"
    materialize(root)
    benchmark = MathOptimizationBenchmark()
    tasks = benchmark.load_tasks({"tasks_dir": str(root)})
    assert {task.task_id for task in tasks} == {
        "math_non_obtuse_mesh",
        "math_robot_routing",
    }
    for task in tasks:
        task_ids = task.task_id if as_string else [task.task_id]
        config = {"tasks_dir": str(root), "task_ids": task_ids}
        selected = benchmark.load_tasks(config)
        assert [item.task_id for item in selected] == [task.task_id]
        assert config["task_ids"] == task_ids


@pytest.mark.parametrize(
    "task_ids, expected",
    [
        (["non_obtuse_mesh"], {"math_non_obtuse_mesh"}),
        (["tb2_robot_routing"], {"math_robot_routing"}),
        (
            ["math_non_obtuse_mesh", "robot_routing"],
            {"math_non_obtuse_mesh", "math_robot_routing"},
        ),
        ([], {"math_non_obtuse_mesh", "math_robot_routing"}),
    ],
)
def test_task_id_filter_preserves_existing_aliases(tmp_path, task_ids, expected):
    pytest.importorskip("scipy")
    from alphadiana.benchmarks.math_optimization.benchmark import (
        MathOptimizationBenchmark,
    )
    from alphadiana.benchmarks.math_optimization.pack import materialize

    root = tmp_path / "tasks"
    materialize(root)
    benchmark = MathOptimizationBenchmark()
    selected = benchmark.load_tasks({"tasks_dir": str(root), "task_ids": task_ids})
    assert {task.task_id for task in selected} == expected
    with pytest.raises(ValueError, match="no loadable tasks matching task_ids"):
        benchmark.load_tasks(
            {"tasks_dir": str(root), "task_ids": ["math_unknown_task"]}
        )


def test_pack_independent_of_diana_and_apollo(tmp_path):
    pytest.importorskip("scipy")
    from alphadiana.benchmarks.math_optimization.pack import materialize, mesh_case
    from alphadiana.benchmarks.math_optimization.benchmark import (
        MathOptimizationBenchmark,
    )

    root = tmp_path / "tasks"
    materialize(root)
    tasks = MathOptimizationBenchmark().load_tasks({"tasks_dir": str(root)})
    assert len(tasks) == 2
    for task in tasks:
        assert len(task.metadata["math_manifest"]["case_ids"]) == 3
    case, certificate = mesh_case(5113, "check")
    assert grade("non_obtuse_mesh", case, certificate)["completed"]
    # Execute the exported evaluator with no installed Diana/Apollo, on a tiny
    # real subprocess fixture (full-scale geometry is validated above).
    tests = root / "robot_routing/tests"
    tiny = tmp_path / "tiny.json"
    tiny.write_text(json.dumps([grid([([0, 0], [1, 0])])]))
    program = tmp_path / "solver.py"
    program.write_text('print(\'{"paths":["R"]}\')')
    report = tmp_path / "report.json"
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import importlib.abc, os, runpy, sys\n"
            "class RejectAlpha(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, fullname, path=None, target=None):\n"
            "        if fullname.startswith(('alphadiana', 'alphaapollo', 'alphahebe', 'alphacore')):\n"
            "            raise AssertionError('exported worker imported ' + fullname)\n"
            "sys.meta_path.insert(0, RejectAlpha())\n"
            "sys.path.insert(0, os.getcwd())\n"
            "runpy.run_module('math_task.evaluate', run_name='__main__')\n",
            "--task",
            "robot_routing",
            "--cases",
            str(tiny),
            "--program",
            str(program),
            "--report",
            str(report),
        ],
        cwd=tests,
        check=True,
        capture_output=True,
    )
    assert json.loads(report.read_text())["completed"]
    with pytest.raises(FileExistsError):
        materialize(root)


def test_mesh_order_invariance():
    pytest.importorskip("scipy")
    from alphadiana.benchmarks.math_optimization.pack import mesh_case

    case, certificate = mesh_case(5147, "check")
    a = grade("non_obtuse_mesh", case, certificate)
    b = grade(
        "non_obtuse_mesh",
        dict(case, fixed_points=case["fixed_points"][::-1]),
        {"added_points": certificate["added_points"][::-1]},
    )
    assert a == b and a["completed"]


def test_candidate_timeout(tmp_path, monkeypatch):
    from alphadiana.benchmarks.math_optimization import evaluate as module

    monkeypatch.setattr(module, "TIMEOUT_SECONDS", 1)
    program = tmp_path / "solver.py"
    program.write_text("import time\ntime.sleep(10)")
    report = evaluate("robot_routing", [grid([([0, 0], [1, 0])])], program)
    assert report["cases"][0]["error"] == "candidate timeout"


def test_candidate_output_limit(tmp_path, monkeypatch):
    from alphadiana.benchmarks.math_optimization import evaluate as module

    monkeypatch.setattr(module, "OUTPUT_BYTES", 1024)
    program = tmp_path / "solver.py"
    program.write_text('print("x"*10000)')
    report = evaluate("robot_routing", [grid([([0, 0], [1, 0])])], program)
    assert not report["cases"][0]["valid"]


def test_registered_without_optional_geometry_import():
    # Other built-in scorers may require optional deps, so exercise registration
    # directly in a fresh process without importing geometry.
    code = """import sys
import alphadiana.benchmarks.math_optimization.benchmark
import alphadiana.benchmarks.math_optimization.scorer
from alphadiana.workflows.setup.components import BenchmarkRegistry, ScorerRegistry
assert 'math_optimization' in BenchmarkRegistry.list()
assert 'math_optimization' in ScorerRegistry.list()
assert 'scipy' not in sys.modules
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_full_scale_routing_feedback():
    """A real 1000-robot baseline reaches goals but is correctly not feasible."""
    from collections import deque
    from alphadiana.benchmarks.math_optimization.pack import routing_case
    from alphadiana.benchmarks.math_optimization.routing import MOVES

    case = routing_case(275015, "large")
    walls = {tuple(c) for c in case["obstacles"]}
    paths = []
    for robot in case["agents"]:
        start, goal = tuple(robot["start"]), tuple(robot["goal"])
        parents = {start: None}
        queue = deque([start])
        while goal not in parents:
            x, y = queue.popleft()
            for action, (dx, dy) in MOVES.items():
                dest = (x + dx, y + dy)
                if (
                    0 <= dest[0] < case["width"]
                    and 0 <= dest[1] < case["height"]
                    and dest not in walls
                    and dest not in parents
                ):
                    parents[dest] = ((x, y), action)
                    queue.append(dest)
        moves = []
        cell = goal
        while cell != start:
            cell, action = parents[cell]
            moves.append(action)
        paths.append("".join(reversed(moves)))
    result = grade("robot_routing", case, {"paths": paths})
    assert result["valid"] and not result["completed"]
    metrics = result["metrics"]
    assert metrics["vertex_conflicts"] + metrics["edge_swaps"] > 0
    assert 0 < metrics["conflicting_robots"] <= 1000
    assert metrics["makespan"] == max(map(len, paths))
    assert metrics["total_arrival_time"] == sum(map(len, paths))


def test_configuration_requires_metric_scorer_and_container():
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.config.validator import ConfigValidator

    config = ExperimentConfig(
        agent_name="direct_llm",
        agent_version="1.0",
        benchmark_name="math_optimization",
        scorer_name="exact_match",
    )
    errors = ConfigValidator().validate(config)
    assert any("raw-metric scorer" in e for e in errors)
    assert any("supported TB2 container" in e for e in errors)
    assert any("exported tasks_dir" in e for e in errors)
