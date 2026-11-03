"""Provider tests preserved from Apollo while online verifier tests remain there."""
from __future__ import annotations
import hashlib
import json
import zipfile
from pathlib import Path
import pytest
from alphadiana.data_preprocess.math.task import MathTask, metadata_record
from alphadiana.data_preprocess.math.horizon_math.problem import HorizonMathDataError, load_tasks
FIXTURE_SOURCE = Path(__file__).parent / "fixtures/horizon_math"

@pytest.fixture
def upstream_root(tmp_path: Path) -> Path:
    """Materialize the constructed three-mode fixture in HorizonMath's layout."""

    root = tmp_path / "HorizonMath"
    data = root / "data"
    scripts = root / "scripts"
    data.mkdir(parents=True)
    scripts.mkdir()
    for name in ("problems_full.json", "baselines.json"):
        (data / name).write_bytes((FIXTURE_SOURCE / "catalog" / name).read_bytes())
    (scripts / "evaluate.py").write_bytes((FIXTURE_SOURCE / "scripts" / "evaluate.py").read_bytes())
    return root


def test_load_tasks_projects_only_public_catalog_fields(upstream_root: Path) -> None:
    tasks = load_tasks(upstream_root)

    assert tuple(task.input_id for task in tasks) == (
        "numeric_demo",
        "best_known_demo",
        "construction_demo",
    )
    assert all(isinstance(task, MathTask) for task in tasks)
    assert tasks[0].metadata["evaluation_mode"] == "ground_truth_computable"
    assert set(tasks[0].metadata) == {
        "benchmark",
        "task_id",
        "domain",
        "output_type",
        "evaluation_mode",
        "solvability",
        "source_url",
    }
    assert "numeric_value" not in tasks[0].metadata
    assert "123456789.9876543210123456789" not in repr(tasks[0])


def test_load_tasks_rejects_duplicate_problem_ids(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    record = {
        "id": "duplicate",
        "prompt": "A public problem.",
        "output_type": "constant",
        "domain": "number_theory",
        "evaluation_mode": "ground_truth_computable",
        "solvability": 0,
    }
    (data / "problems_full.json").write_text(
        json.dumps([record, record]),
        encoding="utf-8",
    )

    with pytest.raises(HorizonMathDataError, match="duplicate HorizonMath problem id"):
        load_tasks(tmp_path)
