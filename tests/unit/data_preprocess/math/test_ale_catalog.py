"""Provider tests preserved from Apollo while online verifier tests remain there."""
from __future__ import annotations
import hashlib
import json
import zipfile
from pathlib import Path
import pytest
from alphadiana.data_preprocess.math.task import MathTask, metadata_record
from alphadiana.data_preprocess.math.ale_bench import ALE_BENCH_CODE_LANGUAGE, ALE_BENCH_SOURCE_REVISION, AleBenchDataError, load_tasks
STATEMENTS = {"ahc017": "Place one non-overlapping rectangle around every requested point.", "ahc039": "Select profitable oil fields under the task constraints."}

def _write_task_archive(
    root: Path,
    *,
    task_id: str = "ahc017",
    score_direction: str = "minimize",
    statement: str | None = None,
    example_input: str = "official sample input\n",
) -> None:
    data = {
        "metadata": {
            "problem_id": task_id,
            "title": f"Task {task_id}",
            "problem_type": "batch",
            "score_type": score_direction,
            "contest_url": f"https://atcoder.jp/contests/{task_id}",
        },
        "constraints": {"time_limit": 5.0, "memory_limit": 1073741824},
        "image_files": {"./images/diagram.png": ["diagram.png"]},
        "seeds": {"public": [100], "private": [99991]},
        "private_marker": "must-not-enter-workflow-input",
    }
    with zipfile.ZipFile(root / f"{task_id}.zip", "w") as archive:
        # Official ALE-Bench archives use a repeated separator after task_id.
        archive.writestr(f"{task_id}//data.json", json.dumps(data))
        archive.writestr(
            f"{task_id}//statement_en.md",
            STATEMENTS[task_id] if statement is None else statement,
        )
        archive.writestr(f"{task_id}//example_input.txt", example_input)
        archive.writestr(f"{task_id}//example_output.txt", "official sample output\n")
        archive.writestr(f"{task_id}//tools/README.md", "official tools guide\n")
        archive.writestr(f"{task_id}//images/diagram.png", b"fixture-png")


def test_load_tasks_preserves_official_statement_verbatim(
    tmp_path: Path,
) -> None:
    (tmp_path / "problem_ids.txt").write_text("ahc017\n", encoding="utf-8")
    statement = f"{STATEMENTS['ahc017']}\n"
    _write_task_archive(tmp_path, statement=statement)

    tasks = load_tasks(tmp_path)

    assert len(tasks) == 1
    task = tasks[0]
    assert isinstance(task, MathTask)
    assert task.input_id == "ahc017"
    assert task.problem == statement
    assert task.metadata["benchmark"] == "ale_bench"
    assert task.metadata["task_id"] == "ahc017"
    assert task.metadata["score_direction"] == "minimize"
    assert task.metadata["code_language"] == ALE_BENCH_CODE_LANGUAGE
    assert task.metadata["source_revision"] == ALE_BENCH_SOURCE_REVISION
    asset_directory = Path(task.metadata["public_asset_directory"])
    assert asset_directory.is_absolute()
    assert not asset_directory.exists()
    assert task.metadata["statement_sha256"] == hashlib.sha256(statement.encode()).hexdigest()
    assets = task.metadata["public_assets"]
    assert assets["example_input"] == "official sample input\n"
    assert assets["example_output"] == "official sample output\n"
    assert assets["tools_readme"] == "official tools guide\n"
    assert assets["statement_images"][0]["reference"] == "./images/diagram.png"
    frame = assets["statement_images"][0]["frames"][0]
    assert frame["source_archive_member"] == "ahc017//images/diagram.png"
    assert frame["path"] == "images/diagram.png"
    assert frame["sha256"] == hashlib.sha256(b"fixture-png").hexdigest()
    assert frame["size_bytes"] == len(b"fixture-png")
    assert "data_base64" not in frame
    canonical_assets = json.dumps(
        assets,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    assert task.metadata["public_assets_sha256"] == hashlib.sha256(canonical_assets).hexdigest()
    assert len(task.metadata["catalog_sha256"]) == 64
    assert len(task.metadata["archive_sha256"]) == 64
    public_projection = f"{task.problem}\n{metadata_record(task.metadata)!r}"
    assert "99991" not in public_projection
    assert "must-not-enter-workflow-input" not in public_projection
    assert str((tmp_path / "ahc017.zip").resolve()) not in public_projection


def test_load_tasks_rejects_duplicate_catalog_ids(tmp_path: Path) -> None:
    (tmp_path / "problem_ids.txt").write_text("ahc017\nahc017\n", encoding="utf-8")

    with pytest.raises(AleBenchDataError, match="duplicate task ids"):
        load_tasks(tmp_path)


def test_load_task_rejects_ambiguous_normalized_archive_members(tmp_path: Path) -> None:
    (tmp_path / "problem_ids.txt").write_text("ahc017\n", encoding="utf-8")
    with zipfile.ZipFile(tmp_path / "ahc017.zip", "w") as archive:
        archive.writestr("ahc017/data.json", "{}")
        archive.writestr("ahc017//data.json", "{}")
        archive.writestr("ahc017//statement_en.md", STATEMENTS["ahc017"])

    with pytest.raises(AleBenchDataError, match="ambiguous 'data.json' members"):
        load_tasks(tmp_path)


def test_load_task_rejects_archive_path_traversal(tmp_path: Path) -> None:
    (tmp_path / "problem_ids.txt").write_text("ahc017\n", encoding="utf-8")
    with zipfile.ZipFile(tmp_path / "ahc017.zip", "w") as archive:
        archive.writestr("ahc017/../data.json", "{}")
        archive.writestr("ahc017//statement_en.md", STATEMENTS["ahc017"])

    with pytest.raises(AleBenchDataError, match="unsafe member path"):
        load_tasks(tmp_path)
