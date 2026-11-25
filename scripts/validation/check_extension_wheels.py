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
has_bio = profile in ("bio", "upgrade")
has_robotics = profile in ("robotics", "upgrade")
assert Path(alphadiana.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
assert HarnessAgent is ApolloAgent
public_apollo = {}
exec("from alphadiana.integrations.apollo import *", public_apollo)
assert public_apollo["ApolloAgent"] is HarnessAgent
assert ("ApolloRoboticsAgent" in public_apollo) == has_robotics
assert pickle.loads(b"calphadiana.integrations.apollo.adapter\nApolloAgent\n.") is ApolloAgent
assert "alphaapollo" not in sys.modules

register_builtin_components()
benchmarks = BenchmarkRegistry.list()
assert "aime" in benchmarks and "terminal_bench2" in benchmarks
assert ("gears_perturb" in benchmarks) == has_bio
assert ("perturbhd" in benchmarks) == has_bio
assert ("robodojo" in benchmarks) == has_robotics
assert ("direct_bio" in AgentRegistry.list()) == has_bio
assert ("profile_mae" in MetricRegistry.list()) == has_bio
assert ("apollo_robot_pi" in AgentRegistry.list()) == has_robotics
assert ("native_episode" in ScorerRegistry.list()) == has_robotics
assert (importlib.util.find_spec("alphadiana.bio") is not None) == has_bio
assert (importlib.util.find_spec("alphadiana.analysis.dialogue") is not None) == has_bio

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
if has_bio:
    from alphadiana.bio.knowledge_graph import KnowledgeGraphSnapshot as Legacy
    from alphadiana.benchmarks.bio.knowledge_graph import KnowledgeGraphSnapshot
    assert Legacy is KnowledgeGraphSnapshot
    from importlib.resources import files
    from alphadiana.benchmarks.bio.manifest import BioManifest
    schema = files("alphadiana.bio").joinpath("json", "bio_evaluation_manifest.json")
    assert json.loads(schema.read_text(encoding="utf-8")) == BioManifest.model_json_schema()
    assert pickle.loads(b"calphadiana.bio.manifest\nBioManifest\n.") is BioManifest
if has_robotics:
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

    for path in args.dependency_path:
        if not path.is_dir() or any(
            (path / package).exists()
            for package in ("alphadiana", "alphadiana_bio", "alphadiana_robotics")
        ):
            raise ValueError(f"Expected a dependency-only site directory: {path}")
    profiles = {"base": (), "bio": (args.bio,), "robotics": (args.robotics,)}
    if args.previous_diana:
        profiles["upgrade"] = (args.bio, args.robotics)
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
        if args.dependency_path:
            site_dir = Path(subprocess.check_output(
                [python, "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                env=env, text=True,
            ).strip())
            (site_dir / "wheel-check-dependencies.pth").write_text(
                "".join(f"{path}\n" for path in args.dependency_path), encoding="utf-8"
            )
        with (scratch / "install.log").open("w") as log:
            pip = [python, "-m", "pip", "install", "--no-deps"]
            if profile == "upgrade":
                subprocess.run(
                    [*pip, "--ignore-installed", args.core, args.cli, args.previous_diana],
                    check=True, env=env, stdout=log, stderr=subprocess.STDOUT,
                )
                subprocess.run(
                    [*pip, "--force-reinstall", args.diana, *companions],
                    check=True, env=env, stdout=log, stderr=subprocess.STDOUT,
                )
            else:
                subprocess.run(
                    [*pip, "--ignore-installed", args.core, args.cli, args.diana, *companions],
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
        if profile in ("bio", "upgrade"):
            for module, arguments in (
                ("alphadiana.bio.schema_export", []),
                ("alphadiana.bio.example", ["--help"]),
                ("alphadiana.bio.single_cell_mcp", ["--help"]),
            ):
                with (scratch / f"{module}.log").open("w") as log:
                    subprocess.run([python, "-I", "-m", module, *arguments], cwd=scratch,
                                   check=True, env=env, stdout=log, stderr=subprocess.STDOUT)
        print(json.dumps(inventory))


    if "upgrade" in profiles:
        runner = args.output / "robotics/env/bin/python"
        child = args.output / "upgrade/env/bin/python"
        worker = subprocess.check_output(
            [runner, "-I", "-c", "from alphadiana.integrations.apollo import robotics_worker; "
             "print(robotics_worker.__file__)"],
            env=env, text=True,
        ).strip()
        subprocess.run(
            [child, "-I", "-c",
             "import runpy, sys; "
             "from alphadiana.integrations.apollo.robotics_gate import check_code; "
             "worker = runpy.run_path(sys.argv[1]); "
             "identity = worker['code_identity'](('alphadiana',)); "
             "assert len(check_code(identity)['alphadiana']['robotics_sources']) == 2",
             worker],
            cwd=args.output, check=True, env=env,
        )
        print("Separate installed robotics worker and child sources verified.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "cli", "diana", "bio", "robotics", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--previous-diana", type=Path, help="monolithic Diana wheel for an upgrade check")
    parser.add_argument(
        "--dependency-path", type=Path, action="append", default=[],
        help="additional site directory containing dependencies only",
    )
    args = parser.parse_args()
    for name, value in vars(args).items():
        if isinstance(value, Path):
            setattr(args, name, value.resolve())
    args.dependency_path = [path.resolve() for path in args.dependency_path]
    verify(args)


if __name__ == "__main__":
    main()
