"""Exercise clean Diana wheel installations and legacy extension entry points."""

from __future__ import annotations

import argparse
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile


PROBE = r'''
import importlib.util
import json
import pickle
import runpy
import sys
from pathlib import Path

import alphadiana
from alphadiana.harness.apollo import ApolloAgent as HarnessAgent
from alphadiana.integrations.apollo import ApolloAgent
from alphadiana.workflows.setup.components import (
    AgentRegistry, BenchmarkRegistry, MetricRegistry, ScorerRegistry,
    register_builtin_components,
)

profile = sys.argv[1]
assert Path(alphadiana.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
assert HarnessAgent is ApolloAgent
assert pickle.loads(b"calphadiana.integrations.apollo.adapter\nApolloAgent\n.") is ApolloAgent
assert "alphaapollo" not in sys.modules

register_builtin_components()
benchmarks = BenchmarkRegistry.list()
assert "aime" in benchmarks and "terminal_bench2" in benchmarks
assert ("gears_perturb" in benchmarks) == (profile == "bio")
assert ("perturbhd" in benchmarks) == (profile == "bio")
assert ("robodojo" in benchmarks) == (profile == "robotics")
assert ("direct_bio" in AgentRegistry.list()) == (profile == "bio")
assert ("profile_mae" in MetricRegistry.list()) == (profile == "bio")
assert ("apollo_robot_pi" in AgentRegistry.list()) == (profile == "robotics")
assert ("native_episode" in ScorerRegistry.list()) == (profile == "robotics")
assert (importlib.util.find_spec("alphadiana.bio") is not None) == (profile == "bio")

if profile == "base":
    from alphadiana.data_preprocess.command_api import available_builders
    assert not any(name.startswith("robotics.") for name in available_builders())
    for name, extra in (("perturbhd", "bio"), ("robodojo", "robotics")):
        try:
            BenchmarkRegistry.get(name)
        except KeyError as exc:
            assert f"alphadiana[{extra}]" in str(exc)
        else:
            raise AssertionError(f"{name} is available without its companion")
    example = runpy.run_path(sys.argv[2])
    assert example["run"](Path("fixture-result")) == {
        "records": 1, "correct": 1, "subject_calls": 1, "resume_unchanged": True,
    }
elif profile == "bio":
    from alphadiana.bio.knowledge_graph import KnowledgeGraphSnapshot as Legacy
    from alphadiana.benchmarks.bio.knowledge_graph import KnowledgeGraphSnapshot
    assert Legacy is KnowledgeGraphSnapshot
elif profile == "robotics":
    from importlib.resources import files
    from alphadiana.benchmarks.robotics._catalogs import catalog_bytes
    from alphadiana.data_preprocess.command_api import get_builder
    name = "robocasa365_target50.jsonl"
    assert catalog_bytes(name) == files("alphadiana.benchmarks.robotics").joinpath(name).read_bytes()
    assert get_builder("robotics.prepare_robodojo").__name__.endswith("prepare_robodojo")

print(json.dumps({"profile": profile, "benchmarks": benchmarks}))
'''


def wheel_payload(path: Path) -> set[str]:
    """Return the files the wheel contributes to the installed package tree."""
    with ZipFile(path) as wheel:
        return {
            name for name in wheel.namelist()
            if name.startswith(("alphadiana/", "alphadiana_bio/", "alphadiana_robotics/"))
            and not name.endswith("/")
        }


def verify(args) -> None:
    payloads = {path.name: wheel_payload(path) for path in (args.diana, args.bio, args.robotics)}
    for (first, files), (second, other) in itertools.combinations(payloads.items(), 2):
        overlap = files & other
        if overlap:
            raise ValueError(f"{first} and {second} both install: {sorted(overlap)}")

    profiles = {"base": (), "bio": (args.bio,), "robotics": (args.robotics,)}
    env = {**os.environ, "PYTHONPATH": "", "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    example = Path(__file__).resolve().parents[2] / "examples" / "evaluate_local.py"
    args.output.mkdir(parents=True, exist_ok=False)

    for profile, companions in profiles.items():
        scratch = args.output / profile
        scratch.mkdir()
        venv = scratch / "env"
        subprocess.run(
            [sys.executable, "-m", "venv", "--system-site-packages", "--without-pip", venv],
            check=True, env=env,
        )
        python = venv / "bin" / "python"
        with (scratch / "install.log").open("w") as log:
            subprocess.run(
                [python, "-m", "pip", "install", "--ignore-installed", "--no-deps",
                 args.core, args.cli, args.diana, *companions],
                check=True, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
        checked = subprocess.run(
            [python, "-I", "-c", PROBE, profile, example], cwd=scratch,
            check=True, env=env, capture_output=True, text=True,
        )
        inventory = json.loads(checked.stdout.splitlines()[-1])
        listing = subprocess.check_output(
            [venv / "bin" / "alphadiana", "list-benchmarks"],
            cwd=scratch, env=env, text=True,
        )
        (scratch / "benchmarks.txt").write_text(listing, encoding="utf-8")
        assert all(name in listing for name in inventory["benchmarks"]), inventory
        if profile == "bio":
            for module, arguments in (
                ("alphadiana.bio.schema_export", []),
                ("alphadiana.bio.example", ["--help"]),
                ("alphadiana.bio.single_cell_mcp", ["--help"]),
            ):
                with (scratch / f"{module}.log").open("w") as log:
                    subprocess.run([python, "-I", "-m", module, *arguments], cwd=scratch,
                                   check=True, env=env, stdout=log, stderr=subprocess.STDOUT)
        print(json.dumps(inventory))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "cli", "diana", "bio", "robotics", "output"):
        parser.add_argument(f"--{name}", type=lambda path: Path(path).resolve(), required=True)
    verify(parser.parse_args())


if __name__ == "__main__":
    main()
