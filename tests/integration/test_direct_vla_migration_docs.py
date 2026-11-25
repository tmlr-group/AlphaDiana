"""Migration examples must validate through Diana's public configuration path."""

import sys
from pathlib import Path

import pytest

from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator

RECIPE = "examples/robotics/configs/runs/libero_openpi_pi05_episode_parallel.yaml"
DOCS = Path(__file__).resolve().parents[2] / "docs" / "migrations"


def apollo_recipe() -> Path:
    """Resolve the documented recipe exactly as the examples do."""
    alphaapollo = pytest.importorskip("alphaapollo")
    return Path(alphaapollo.__file__).resolve().parents[1] / RECIPE


@pytest.fixture(scope="module")
def recipe():
    path = apollo_recipe()
    if not path.is_file():
        pytest.skip(f"Apollo source checkout with {RECIPE} is not available")
    return path


@pytest.mark.parametrize(
    "doc,max_concurrent",
    [
        ("direct-vla-native-harness.md", 8),
        ("resident-direct-vla.md", 16),
    ],
)
def test_migration_example_validates_through_the_public_entry_point(
    recipe, doc, max_concurrent
):
    text = (DOCS / doc).read_text(encoding="utf-8")
    assert "redo_all=True" in text
    assert 'apollo_config="config/' not in text
    assert 'apollo_config="path/to/' not in text
    config = ExperimentConfig(
        benchmark_name="libero",
        agent_name="direct_vla",
        agent_version="0.1",
        agent_config={
            "apollo_config": str(recipe),
            "python_executable": sys.executable,
            "timeout": 172800,
        },
        scorer_name="native_episode",
        redo_all=True,
        task_retries=0,
        max_concurrent=max_concurrent,
        num_samples=1,
    )
    assert ConfigValidator().validate(config) == []


def test_both_examples_resolve_one_existing_absolute_recipe(recipe):
    for doc in ("direct-vla-native-harness.md", "resident-direct-vla.md"):
        text = (DOCS / doc).read_text(encoding="utf-8")
        assert "libero_openpi_pi05_episode_parallel.yaml" in text
    assert recipe.is_absolute() and recipe.is_file()
