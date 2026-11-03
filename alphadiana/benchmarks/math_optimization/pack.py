"""Export two fixed 1000-scale tasks to Diana's existing TB2 container format."""

from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from .evaluate import VERSION

SOURCE = Path(__file__).parent
TASKS = ("non_obtuse_mesh", "robot_routing")


def mesh_case(seed: int, case_id: str) -> tuple[dict, dict]:
    import numpy as np
    from .mesh import MeshCase, generate_geometry, measure

    spec = MeshCase(case_id, 1000, seed, (36, 37))
    geometry = generate_geometry(spec)
    rng = np.random.default_rng(seed + 9871)

    # Axis exchange is an exact isometry; arbitrary rotations introduce
    # rounding in the collinear boundary and can create Qhull slivers.
    def transform(points):
        return np.asarray(points)[:, ::-1].copy()

    fixed = transform(geometry.fixed_points)
    rng.shuffle(fixed)
    case = {
        "id": case_id,
        "fixed_points": fixed.tolist(),
        "domain_polygon": transform(geometry.domain_polygon).tolist(),
        "output_point_limit": spec.output_point_limit,
    }
    certificate = {"added_points": transform(geometry.completion_certificate).tolist()}
    if not measure(case, certificate)[1]:
        raise ValueError(f"{case_id}: feasibility certificate failed")
    if measure(case, {"added_points": []})[1]:
        raise ValueError(f"{case_id}: already solved")
    return case, certificate


def routing_case(seed: int, case_id: str) -> dict:
    from .routing import GridCase, generate_instance

    spec = GridCase(case_id, 89, 89, 1000, seed, 400)
    instance = generate_instance(spec)
    return {
        "id": case_id,
        "width": spec.width,
        "height": spec.height,
        "max_steps": spec.max_steps,
        "obstacles": [list(p) for p in sorted(instance.obstacles)],
        "agents": [
            {"start": list(a.start), "goal": list(a.goal)} for a in instance.agents
        ],
    }


INSTRUCTIONS = {
    "non_obtuse_mesh": """Repair the Delaunay triangulation of 1000 fixed planar points by adding points.
Do not move or remove original points. Added points must be finite, distinct (minimum
separation greater than 1e-10), within the original convex hull, and at most 3000.
The verifier rebuilds the triangulation with SciPy 1.14.1, requires every input point
to participate, and counts a triangle as obtuse above 90 + 1e-8 degrees.
Output exactly {"added_points": [[x, y], ...]}.
Raw feedback: obtuse_triangles, total_angle_excess_degrees (sum of the largest angle
minus 90 over obtuse triangles), max_angle_degrees, added_points. Completion means
zero obtuse triangles. Once complete, reduce added points; angles below 90 do not
need further minimization. There is no weighted score or optimization reward.
""",
    "robot_routing": """Plan routes for 1000 robots on an 89 by 89 warehouse grid in at most 400 steps.
Coordinates are [x,y]. Actions U/D/L/R/W mean (0,-1)/(0,1)/(-1,0)/(1,0)/(0,0).
Output exactly {"paths": ["move string for robot 0", ...]} in input robot order.
Short paths implicitly wait until step 400; robots never disappear at goals.
All robots must finish at their goals, without moving outside the map or into walls.
Collisions are counted but do NOT block motion. Each pair sharing a vertex at each
step contributes one vertex conflict. Each pair swapping positions in a step
contributes one edge swap. conflicting_robots counts distinct involved robots.
Raw feedback: vertex_conflicts, edge_swaps, conflicting_robots, makespan,
total_arrival_time. Arrival is the first time after which the robot remains at its
goal through step 400. Completion requires zero conflicts. Costs are still measured
for colliding submissions but do not imply feasibility. No weighted score is used.
""",
}


def write_json(path: Path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def materialize(output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"refusing to overwrite {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".math-pack-", dir=output.parent
    ) as temporary:
        staging = Path(temporary) / "tasks"
        staging.mkdir()
        _write_pack(staging)
        staging.rename(output)


def _write_pack(output: Path) -> None:
    for task in TASKS:
        root = output / task
        env = root / "environment"
        tests = root / "tests"
        env.mkdir(parents=True)
        tests.mkdir()
        if task == "non_obtuse_mesh":
            public, _ = mesh_case(5101, "public")
            cases = [
                mesh_case(seed, f"eval-{i}")[0]
                for i, seed in enumerate((5113, 5147, 5171))
            ]
        else:
            public = routing_case(197, "public")
            cases = [
                routing_case(seed, f"eval-{i}")
                for i, seed in enumerate((275015, 304223, 333667))
            ]
        write_json(env / "problem.json", public)
        write_json(tests / "cases.json", cases)
        instruction = (
            INSTRUCTIONS[task]
            + """
Implement /workspace/solver.py as a general Python algorithm. Every evaluation
starts a fresh process, sends ONE case JSON on stdin, and expects ONE result JSON
on stdout. Read problem.json only for local experimentation; evaluation inputs
may differ. NumPy 2.2.6 and SciPy 1.14.1 are available. Each case has a fixed 240s
CPU/wall limit, 4 GiB address-space limit and 16 MiB output limit. Results contain
per-case validity, completion, and raw metrics only. Do not edit verifier files.
"""
        )
        (root / "instruction.md").write_text(instruction)
        (env / "README.md").write_text(instruction)
        (env / "solver.py").write_text(
            'import json, sys\nproblem = json.load(sys.stdin)\nraise NotImplementedError("Implement a general solver")\n'
        )
        (env / "Dockerfile").write_text("""FROM python:3.12-slim
RUN pip install --no-cache-dir numpy==2.2.6 scipy==1.14.1
WORKDIR /workspace
COPY problem.json solver.py README.md ./
""")
        (root / "task.toml").write_text(f"""[metadata]
category = "math_optimization"
difficulty = "hard"
[environment]
docker_image = "alphadiana-math-{task.replace("_", "-")}:local"
build_timeout_sec = 600
[agent]
timeout_sec = 1800
[verifier]
timeout_sec = 780
""")
        package = tests / "math_task"
        package.mkdir()
        (package / "__init__.py").write_text("")
        for name in ("mesh.py", "routing.py"):
            shutil.copy2(SOURCE / name, package / name)
        shutil.copy2(SOURCE / "evaluate.py", package / "_evaluation.py")
        shutil.copy2(SOURCE / "_worker_cli.py", package / "evaluate.py")
        shutil.copy2(SOURCE / "NOTICE.md", tests / "NOTICE.md")
        shutil.copy2(SOURCE / "LICENSE", tests / "LICENSE")
        # JSON travels through the existing reward transport, interpreted by the
        # dedicated scorer rather than the TB2 binary reward parser.
        (tests / "test.sh").write_text(f"""#!/bin/sh
set -eu
mkdir -p /logs/verifier
rm -f /logs/verifier/reward.txt
cd /tests
python -m math_task.evaluate --task {task} --cases /tests/cases.json --program /workspace/solver.py --report /logs/verifier/metrics.json
cp /logs/verifier/metrics.json /logs/verifier/reward.txt
""")
        write_json(
            root / "manifest.json",
            {
                "schema_version": VERSION,
                "task": task,
                "case_ids": [c["id"] for c in cases],
                "cases_sha256": hashlib.sha256(
                    (tests / "cases.json").read_bytes()
                ).hexdigest(),
            },
        )
    # Includes code, instructions and data, so the exported pack is auditable.
    write_json(
        output / "sha256.json",
        {
            str(p.relative_to(output)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(output.rglob("*"))
            if p.is_file()
        },
    )


def main(argv=None):
    """Compatibility command for the Core math pack exporter."""
    from alphadiana._cli_compat import cli_module

    return cli_module("math_pack").main(argv)


if __name__ == "__main__":
    main()
