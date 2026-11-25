"""Provider tests preserved from Apollo while online verifier tests remain there."""
from __future__ import annotations
import hashlib
import json
import zipfile
from pathlib import Path
import pytest
from alphadiana.data_preprocess.math.task import MathTask, metadata_record
from alphadiana.data_preprocess.math.algotune import SOURCE_REVISION, load_tasks
FIXTURE_ROOT = Path(__file__).parent / "fixtures/algotune"

def test_load_tasks_projects_official_layout_without_importing_task_modules() -> None:
    tasks = load_tasks(FIXTURE_ROOT)
    task_root = FIXTURE_ROOT / "AlgoTuneTasks" / "toy_speed"

    assert len(tasks) == 1
    assert isinstance(tasks[0], MathTask)
    assert tasks[0].input_id == "toy_speed"
    assert tasks[0].problem == (task_root / "description.txt").read_text(encoding="utf-8").strip()
    assert dict(tasks[0].metadata) == {
        "benchmark": "algotune",
        "task_id": "toy_speed",
        "category": "test_optimization",
        "source_url": "https://github.com/oripress/AlgoTune",
        "source_revision": SOURCE_REVISION,
        "source_path": "AlgoTuneTasks/toy_speed",
        "description_sha256": hashlib.sha256(
            (task_root / "description.txt").read_bytes()
        ).hexdigest(),
        "implementation_sha256": hashlib.sha256(
            (task_root / "toy_speed.py").read_bytes()
        ).hexdigest(),
        "score_direction": "maximize",
    }


def test_load_tasks_rejects_an_incomplete_official_task(tmp_path: Path) -> None:
    task_root = tmp_path / "AlgoTuneTasks" / "missing_source"
    task_root.mkdir(parents=True)
    (task_root / "description.txt").write_text("A task", encoding="utf-8")

    with pytest.raises(ValueError, match="missing_source.*missing_source.py"):
        load_tasks(tmp_path)
