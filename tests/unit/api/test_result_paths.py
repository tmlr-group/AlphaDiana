"""Task IDs and remote workspace labels belong to the result namespace."""

import sys

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.reader import load_jsonl_records
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


def test_logprob_sidecar_roundtrip_preserves_unicode_separators(tmp_path):
    store = ResultStore(str(tmp_path), "run")
    rows = [{"token": "a\u0085b\u2028c\u2029d"}, {"token": "next"}]
    path = store.write_logprobs_jsonl("sample", rows)
    assert load_jsonl_records(path) == rows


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
    assert (store.artifacts_dir / ref).read_text(encoding="utf-8") == "fixture"
    assert (tmp_path / "run" / "tasks" / "group" / "sample.json").is_file()


@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_workspace_file_and_directory_conflict_is_rejected_as_a_batch(
    tmp_path, failure, reverse
):
    output = tmp_path / "results"
    store = ResultStore(str(output), "run")
    task = BenchmarkTask("sample", "Problem", "1")
    entries = [("/remote/log", "fixture"), ("/remote/log/detail.txt", "fixture")]
    response = AgentResponse(
        answer="1", workspace_file_contents=dict(entries[::-1] if reverse else entries)
    )
    with pytest.raises(ValueError, match="conflict with another file's parent"):
        if failure:
            store.append_error(task, error={"error": "fixture"}, response=response)
        else:
            store.append(task, response, ScoreResult(True, 1, "1", "1"))
    assert not output.exists()


@pytest.mark.parametrize("failure", [False, True])
def test_workspace_rejects_preexisting_link_before_writing(tmp_path, failure):
    output = tmp_path / "results"
    separate = tmp_path / "fixture"
    separate.mkdir()
    store = ResultStore(str(output), "run")
    location = store.artifacts_dir / "sample" / "workspace"
    location.mkdir(parents=True)
    (location / "remote").symlink_to(separate, target_is_directory=True)
    task = BenchmarkTask("sample", "Problem", "1")
    response = AgentResponse(
        answer="1", workspace_file_contents={"/remote/log.txt": "fixture"}
    )
    with pytest.raises(ValueError, match="symbolic links"):
        if failure:
            store.append_error(task, error={"error": "fixture"}, response=response)
        else:
            store.append(task, response, ScoreResult(True, 1, "1", "1"))
    assert not list(separate.iterdir())
    assert not (output / "run.jsonl").exists()


@pytest.mark.parametrize("sidecar", ["float", "compact"])
def test_direct_sidecar_rejects_preexisting_link(tmp_path, sidecar):
    store = ResultStore(str(tmp_path / "results"), "run")
    separate = tmp_path / "fixture"
    separate.mkdir()
    run = store.output_dir / store.run_id
    run.mkdir(parents=True)
    kind = "logprobs" if sidecar == "float" else "logprobs_int16"
    (run / kind).symlink_to(separate, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic links"):
        if sidecar == "float":
            store.write_logprobs_jsonl("sample", [{}])
        else:
            store.write_logprob_sidecars("sample", {"logprob_int16_records": [{}]})
    assert not list(separate.iterdir())


@pytest.mark.parametrize(
    ("first", "second"), [("Remote", "remote"), ("a\u0345\u0301", "a\u0301\u0345")]
)
def test_workspace_uses_the_destination_volumes_alias_rules(tmp_path, first, second):
    if (
        not first.isascii() or not second.isascii()
    ) and sys.getfilesystemencoding().lower() not in {"utf-8", "utf8"}:
        pytest.skip(
            "Non-ASCII filename alias test requires a UTF-8 filesystem encoding "
            f"(got {sys.getfilesystemencoding()!r})"
        )
    (tmp_path / first).mkdir()
    aliases = (tmp_path / second).exists()
    output = tmp_path / "results"
    store = ResultStore(str(output), "run")
    task = BenchmarkTask("sample", "Problem", "1")
    response = AgentResponse(
        answer="1",
        workspace_file_contents={
            f"/{first}/log": "fixture",
            f"/{second}/log/detail": "fixture",
        },
    )
    score = ScoreResult(True, 1, "1", "1")
    if aliases:
        with pytest.raises(ValueError, match="conflict on the result filesystem"):
            store.append(task, response, score)
        assert not list(output.iterdir())
    else:
        store.append(task, response, score)
        assert (store.artifacts_dir / "sample/workspace" / first / "log").is_file()
        assert (
            store.artifacts_dir / "sample/workspace" / second / "log/detail"
        ).is_file()


def test_logprob_sidecars_validate_both_destinations_before_writing(tmp_path):
    store = ResultStore(str(tmp_path / "results"), "run")
    run = store.output_dir / store.run_id
    original = run / "logprobs" / "sample.jsonl"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"existing fixture")
    (run / "logprobs_int16").write_text("fixture regular file")

    with pytest.raises(ValueError, match="existing non-directory parent"):
        store.write_logprob_sidecars(
            "sample", {"logprob_records": [{}], "logprob_int16_records": [{}]}
        )
    assert original.read_bytes() == b"existing fixture"
