"""Canonical task adapters, retained public commands and stable registry keys."""

from importlib import import_module
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize(("legacy", "canonical"), [
    ("evox.catalog", "skydiscover.catalog"),
    ("evox.arc_catalog", "skydiscover.arc_catalog"),
    ("sky_harbor", "harbor_single_file"),
    ("sky_harbor.podman", "harbor_single_file.podman"),
])
def test_legacy_entry_points_resolve_to_one_implementation(legacy, canonical):
    prefix = "alphadiana.benchmarks."
    old = import_module(prefix + legacy)
    owner = import_module(prefix + canonical)
    assert old is owner
    assert owner.__name__ == prefix + canonical


def test_stable_registry_keys_select_canonical_task_adapters():
    from alphadiana.benchmarks import harbor_single_file
    from alphadiana.benchmarks.registry import BenchmarkRegistry
    from alphadiana.benchmarks.skydiscover import benchmark, problems, scorer
    from alphadiana.scorer.registry import ScorerRegistry

    assert BenchmarkRegistry.get("evox_native") is benchmark.EvoXNativeBenchmark
    assert ScorerRegistry.get("evox_native") is scorer.EvoXNativeScorer
    assert BenchmarkRegistry.get("evox_problems") is problems.EvoXProblemsBenchmark
    assert ScorerRegistry.get("evox_problems") is problems.EvoXProblemsScorer
    assert BenchmarkRegistry.get("sky_harbor") is harbor_single_file.SkyHarborBenchmark
    assert ScorerRegistry.get("sky_harbor") is harbor_single_file.SkyHarborScorer


def test_public_catalog_command_api_uses_the_canonical_owner():
    from alphadiana.benchmarks import command_api
    from alphadiana.benchmarks.skydiscover import catalog

    assert command_api.prepare_evox_catalog is catalog.prepare_catalog
    assert command_api.supported_evox_catalog_tasks is catalog.supported_catalog_tasks


def test_legacy_and_canonical_harbor_commands_hash_identical_task_bytes(tmp_path):
    from alphadiana.benchmarks.harbor_single_file import harbor_task_tree_sha256

    task = tmp_path / "task"
    task.mkdir()
    (task / "instruction.md").write_text("Return one complete Python program.\n")
    expected = harbor_task_tree_sha256(task) + "\n"
    for module in ("harbor_single_file", "sky_harbor"):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "alphadiana.benchmarks." + module, str(task)],
            text=True, capture_output=True, check=True, timeout=15,
        )
        assert result.stdout == expected


@pytest.mark.parametrize("module", [
    "skydiscover.arc_catalog", "evox.arc_catalog",
])
def test_published_arc_preparation_command_keeps_its_arguments(module):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "alphadiana.benchmarks." + module, "--help"],
        text=True, capture_output=True, check=True, timeout=15,
    )
    assert "--arc-repository" in result.stdout
    assert "--revision" in result.stdout
    assert "--output" in result.stdout


def test_legacy_preparation_directory_contains_only_entry_points():
    legacy = import_module("alphadiana.benchmarks.evox")
    source = Path(legacy.__file__).parent
    assert {p.name for p in source.glob("*.py")} == {
        "__init__.py", "catalog.py", "arc_catalog.py",
    }

@pytest.mark.parametrize("module", [
    "ale_bench", "evox_problems", "hle_verified", "frontier_cs",
    "circle_packing_container", "ale._source_output", "ale.ale_native",
])
def test_removed_root_aliases_have_no_parallel_import_owner(module):
    from importlib.util import find_spec

    assert find_spec("alphadiana.benchmarks." + module) is None


def test_registered_task_implementations_use_canonical_owners():
    from alphadiana.benchmarks.ale import ale_bench
    from alphadiana.benchmarks.hle import verified
    from alphadiana.benchmarks.skydiscover import frontier_cs
    from alphadiana.workflows.setup.components import load_builtin_benchmarks
    from alphadiana.benchmarks.registry import BenchmarkRegistry

    load_builtin_benchmarks()
    for key, implementation in [
        ("ale_bench", ale_bench.ALEBenchBenchmark),
        ("hle_verified", verified.HLEVerifiedBenchmark),
        ("frontier_cs", frontier_cs.FrontierCSBenchmark),
    ]:
        assert BenchmarkRegistry.get(key) is implementation
