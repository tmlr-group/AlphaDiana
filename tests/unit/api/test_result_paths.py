"""Task IDs and remote workspace labels belong to the result namespace."""

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("source", ["task", "workspace"])
def test_invalid_result_names_are_rejected_before_writing(tmp_path, failure, source):
    output = tmp_path / "results"
    store = ResultStore(str(output), "run")
    invalid = "nested/../sample"
    task = BenchmarkTask(invalid if source == "task" else "sample", "Problem", "1")
    response = AgentResponse(
        answer="1",
        workspace_file_contents={invalid: "fixture"} if source == "workspace" else {},
    )
    with pytest.raises(ValueError, match="canonical relative path"):
        if failure:
            store.append_error(task, error={"error": "fixture"}, response=response)
        else:
            store.append(task, response, ScoreResult(True, 1, "1", "1"))
    assert not output.exists()


def test_hierarchical_task_and_remote_absolute_label_are_preserved(tmp_path):
    store = ResultStore(str(tmp_path), "run")
    task = BenchmarkTask("group/sample", "Problem", "1")
    response = AgentResponse(
        answer="1", workspace_file_contents={"/remote/log.txt": "fixture"}
    )

    store.append(task, response, ScoreResult(True, 1, "1", "1"))

    (row,) = store.load()
    assert row["task_id"] == "group/sample"
    ref = row["artifact_manifest"]["files"]["workspace_files"]["/remote/log.txt"]
    assert (store.artifacts_dir / ref).read_text() == "fixture"
    assert (tmp_path / "run" / "tasks" / "group" / "sample.json").is_file()
