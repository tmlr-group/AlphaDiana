"""Native review-to-regression acceptance, using constructed saved evidence."""

import base64
import concurrent.futures
import json

import pytest

from alphadiana.results.review import ReviewConflict, ReviewWorkspace

SENTINEL = "PRIVATE_REFERENCE_SENTINEL"


@pytest.fixture
def workspace(tmp_path):
    record = {
        "task_id": "task",
        "sample_index": 0,
        "attempt_id": "failed-attempt",
        "run_id": "run",
        "problem": "Return two",
        "ground_truth": SENTINEL,
        "scorer_name": "exact_match",
        "scorer_config": {},
        "task_metadata": {"private": SENTINEL},
        "predicted": "wrong",
        "raw_output": "An invalid comparison",
        "trajectory": [
            {"role": "tool", "content": "same"},
            {"role": "tool", "content": "same"},
        ],
        "score": 0,
        "correct": False,
        "score_status": "valid_scored",
    }
    (tmp_path / "run.jsonl").write_text(json.dumps(record) + "\n")
    store = ReviewWorkspace(tmp_path)
    source = store.observe(run_id="run")["items"][0]["source"]
    return store, source


def definition():
    return {
        "name": "Failure review",
        "version": "1",
        "dimensions": [
            {
                "name": "effect",
                "type": "numeric",
                "description": "Signed effect",
                "min": -5,
                "max": 5,
            },
            {"name": "valid", "type": "boolean", "description": "Valid comparison"},
            {
                "name": "cause",
                "type": "categorical",
                "description": "Failure class",
                "categories": ["tool", "reasoning"],
            },
            {"name": "notes", "type": "text", "description": "Review notes"},
        ],
    }


def queue(store, source):
    rubric = store.put_rubric(definition=definition(), request_id="rubric")
    return store.create_queue(
        name="Failures", rubric_id=rubric["id"], sources=[source], request_id="queue"
    )


def review():
    return {
        "reviewer": "local:Xuan",
        "authority": "human",
        "values": {
            "effect": {"state": "present", "value": -1},
            "valid": {"state": "present", "value": False},
            "cause": {"state": "present", "value": "tool"},
            "notes": {"state": "present", "value": ""},
        },
        "comment": "Fix comparison",
        "anchor": {"field": "raw_output", "start": 3, "end": 10, "quote": "invalid"},
        "correction": "Valid output",
    }


def complete(store, source):
    q = queue(store, source)
    args = {
        "queue_id": q["id"],
        "position": 0,
        "expected_revision": 0,
        "review": review(),
        "complete": True,
        "request_id": "accept",
    }
    result = store.save_review(**args)
    return q, args, result


def test_review_freeze_reopen_without_source_or_private_projection(workspace):
    store, source = workspace
    before = (store.root / "run.jsonl").read_bytes()
    q, args, accepted = complete(store, source)
    assert store.save_review(**args) == accepted
    assert store.list_queues()[0]["completed"] == 1
    item = store.queue_item(queue_id=q["id"], position=0)
    assert item["accepted"]["review"]["values"] == review()["values"]
    assert item["evidence"]["trajectory"][0] == item["evidence"]["trajectory"][1]
    case = store.create_case(
        name="Regression",
        source=source,
        review_id=accepted["accepted_id"],
        request_id="case",
    )
    frozen = store.freeze(
        name="Regressions",
        members=[{"id": case["id"], "version": 1}],
        request_id="freeze",
    )
    public = [case, frozen, store.list_cases(), item, store.list_freezes()]
    assert SENTINEL not in json.dumps(public)
    private = store.frozen(frozen["id"], scoring=True)
    assert private["cases"][0]["ground_truth"] == SENTINEL
    assert before == (store.root / "run.jsonl").read_bytes()
    (store.root / "run.jsonl").unlink()
    reopened = ReviewWorkspace(store.root)
    assert reopened.frozen(frozen["id"], scoring=True) == private
    assert reopened.save_review(**args) == accepted
    assert reopened.queue_item(queue_id=q["id"], position=0)["source_state"] == "stale"


def test_draft_survives_restart_and_conflicting_writer_is_rejected(workspace):
    store, source = workspace
    q = queue(store, source)
    draft = review()
    draft["values"] = {"effect": {"state": "present", "value": 0}}
    store.save_review(
        queue_id=q["id"],
        position=0,
        expected_revision=0,
        review=draft,
        complete=False,
        request_id="draft",
    )
    reopened = ReviewWorkspace(store.root)
    assert reopened.queue_item(queue_id=q["id"], position=0)["draft"] == draft
    with pytest.raises(ReviewConflict, match="revision"):
        reopened.save_review(
            queue_id=q["id"],
            position=0,
            expected_revision=0,
            review=review(),
            complete=True,
            request_id="stale",
        )
    accepted = reopened.save_review(
        queue_id=q["id"],
        position=0,
        expected_revision=1,
        review=review(),
        complete=True,
        request_id="accept",
    )
    assert accepted["revision"] == 2


@pytest.mark.parametrize("value", [-5, 0, 5])
def test_signed_and_zero_numeric_scores(workspace, value):
    store, source = workspace
    q = queue(store, source)
    assessment = review()
    assessment["values"]["effect"]["value"] = value
    store.save_review(
        queue_id=q["id"],
        position=0,
        expected_revision=0,
        review=assessment,
        complete=True,
        request_id="accept",
    )
    assert (
        store.queue_item(queue_id=q["id"], position=0)["accepted"]["review"]["values"][
            "effect"
        ]["value"]
        == value
    )


@pytest.mark.parametrize(
    "state", [{"state": "missing"}, {"state": "error", "error": "judge unavailable"}]
)
def test_missing_and_evaluator_errors_remain_distinct(workspace, state):
    store, source = workspace
    q = queue(store, source)
    r = review()
    r["values"]["effect"] = state
    store.save_review(
        queue_id=q["id"],
        position=0,
        expected_revision=0,
        review=r,
        complete=True,
        request_id="accept",
    )
    assert (
        store.queue_item(queue_id=q["id"], position=0)["accepted"]["review"]["values"][
            "effect"
        ]
        == state
    )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda r: r.update(authority="official"),
        lambda r: r["values"]["effect"].update(value=True),
        lambda r: r["values"]["effect"].update(value=float("nan")),
        lambda r: r["values"]["valid"].update(value=0),
        lambda r: r["values"]["cause"].update(value="unknown"),
        lambda r: r["values"]["notes"].update(value=None),
        lambda r: r["anchor"].update(quote="mismatched"),
        lambda r: r["values"].pop("notes"),
    ],
)
def test_invalid_assessment_rolls_back(workspace, mutation):
    store, source = workspace
    q = queue(store, source)
    r = review()
    mutation(r)
    with pytest.raises(ValueError):
        store.save_review(
            queue_id=q["id"],
            position=0,
            expected_revision=0,
            review=r,
            complete=True,
            request_id="bad",
        )
    assert store.queue_item(queue_id=q["id"], position=0)["revision"] == 0
    assert store.list_queues()[0]["completed"] == 0


def test_source_change_cannot_retarget_review(workspace):
    store, source = workspace
    q = queue(store, source)
    path = store.root / "run.jsonl"
    path.write_text(path.read_text().replace("wrong", "changed"))
    assert store.queue_item(queue_id=q["id"], position=0)["source_state"] == "stale"
    with pytest.raises(ReviewConflict):
        store.save_review(
            queue_id=q["id"],
            position=0,
            expected_revision=0,
            review=review(),
            complete=True,
            request_id="bad",
        )


def test_duplicate_completion_and_competing_revisions(workspace):
    store, source = workspace
    q = queue(store, source)

    def accept(index):
        try:
            return ReviewWorkspace(store.root).save_review(
                queue_id=q["id"],
                position=0,
                expected_revision=0,
                review=review(),
                complete=True,
                request_id=f"accept-{index}",
            )
        except ReviewConflict:
            return "conflict"

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(accept, range(2)))
    assert results.count("conflict") == 1
    assert store.list_queues()[0]["completed"] == 1


def test_receipt_rejects_reuse_with_other_content(workspace):
    store, source = workspace
    _, args, _ = complete(store, source)
    args["review"]["comment"] = "different"
    with pytest.raises(ReviewConflict, match="request_id"):
        store.save_review(**args)


def test_frozen_versions_are_not_replaced_by_case_edits(workspace):
    store, _source = workspace
    task = {
        "problem": "original",
        "ground_truth": "2",
        "scorer_name": "numeric",
        "attachments": {"file.bin": base64.b64encode(b"\x00\xff").decode()},
    }
    case = store.create_case(name="Manual", manual=task, request_id="c1")
    frozen = store.freeze(
        name="Fixed", members=[{"id": case["id"], "version": 1}], request_id="f"
    )
    task["problem"] = "edited"
    store.create_case(
        name="Archived",
        manual=task,
        case_id=case["id"],
        expected_version=1,
        archived=True,
        request_id="c2",
    )
    assert store.frozen(frozen["id"], scoring=True)["cases"][0]["problem"] == "original"
    with pytest.raises(ValueError, match="archived"):
        store.freeze(
            name="Bad", members=[{"id": case["id"], "version": 2}], request_id="bad"
        )


def test_pagination_over_100_and_query_binding(workspace):
    store, _source = workspace
    path = store.root / "run.jsonl"
    original = json.loads(path.read_text())
    path.write_text(
        "".join(json.dumps({**original, "task_id": str(i)}) + "\n" for i in range(205))
    )
    page = store.observe(run_id="run", limit=100)
    second = store.observe(run_id="run", limit=100, cursor=page["cursor"])
    third = store.observe(run_id="run", limit=100, cursor=second["cursor"])
    assert [len(p["items"]) for p in (page, second, third)] == [100, 100, 5]
    assert third["cursor"] is None
    assert SENTINEL not in json.dumps(page)
    with pytest.raises(ReviewConflict):
        store.observe(run_id="run", cursor=page["cursor"], search="different")
    with path.open("a") as stream:
        stream.write(json.dumps(original) + "\n")
    with pytest.raises(ReviewConflict):
        store.observe(run_id="run", cursor=page["cursor"])


def test_symlink_and_path_escape_refused(workspace, tmp_path):
    store, _source = workspace
    (tmp_path / "alias.jsonl").symlink_to(tmp_path / "run.jsonl")
    for run in ("../run", "/run", "alias"):
        with pytest.raises((ValueError, OSError)):
            store.observe(run_id=run)


def test_partial_import_does_not_create_cases(workspace):
    store, _ = workspace
    tasks = [
        {
            "name": "good",
            "problem": "q",
            "ground_truth": "2",
            "scorer_name": "numeric",
            "attachments": {},
        },
        {"name": "broken"},
    ]
    with pytest.raises(ValueError):
        store.import_cases(content=json.dumps(tasks), format="json", request_id="bad")
    assert store.list_cases() == []
    csv = "name,problem,ground_truth,scorer_name\nzero,Return zero,0,numeric\nnegative,Return negative,-1,numeric\n"
    response = store.import_cases(content=csv, format="csv", request_id="csv")
    assert len(response["cases"]) == 2
    assert store.import_cases(content=csv, format="csv", request_id="csv") == response
    assert len(store.list_cases()) == 2


def test_freeze_copies_and_verifies_required_media(workspace):
    store, _ = workspace
    path = store.root / "run.jsonl"
    record = json.loads(path.read_text())
    content = b"\x00\xff\x11"
    media = store.root / "run/artifacts/inputs/image"
    media.parent.mkdir(parents=True)
    media.write_bytes(content)
    import hashlib

    record["task_attachments"] = {
        "image": {"path": "inputs/image", "sha256": hashlib.sha256(content).hexdigest()}
    }
    path.write_text(json.dumps(record) + "\n")
    source = store.observe(run_id="run")["items"][0]["source"]
    case = store.create_case(name="Media", source=source, request_id="case")
    frozen = store.freeze(
        name="Media", members=[{"id": case["id"], "version": 1}], request_id="freeze"
    )
    media.unlink()
    path.unlink()
    assert (
        base64.b64decode(
            store.frozen(frozen["id"], scoring=True)["cases"][0]["attachments"]["image"]
        )
        == content
    )


def test_accepted_edits_keep_prior_revisions_and_rubrics(workspace):
    store, source = workspace
    q, _, first = complete(store, source)
    changed = review()
    changed["values"]["effect"]["value"] = 0
    second = store.save_review(
        queue_id=q["id"],
        position=0,
        expected_revision=1,
        review=changed,
        complete=True,
        request_id="accept-2",
    )
    with store._read() as db:
        previous = store._get(db, "reviews", first["accepted_id"])
        current = store._get(db, "reviews", second["accepted_id"])
    assert current["previous"] == previous["id"]
    assert previous["review"]["values"]["effect"]["value"] == -1
    new_rubric = definition()
    new_rubric["version"] = "2"
    new_rubric["dimensions"][0]["min"] = 0
    store.put_rubric(definition=new_rubric, request_id="rubric-2")
    assert store.queue_item(queue_id=q["id"], position=0)["rubric"] == definition()


def test_review_cases_execute_through_existing_runner_without_private_reference(
    workspace,
):
    from alphadiana.benchmarks.review_cases import ReviewCasesBenchmark
    from alphadiana.harness.base import Agent, AgentResponse
    from alphadiana.harness.registry import AgentRegistry
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.runner import Runner

    store, source = workspace
    case = store.create_case(name="Replay", source=source, request_id="case")
    frozen = store.freeze(
        name="Replay", members=[{"id": case["id"], "version": 1}], request_id="freeze"
    )
    tasks_seen = []

    class Subject(Agent):
        def setup(self, config):
            pass

        def solve(self, task, sandbox=None):
            assert task.ground_truth is None
            assert SENTINEL not in json.dumps(task.metadata)
            assert SENTINEL not in task.problem
            tasks_seen.append(task.task_id)
            return AgentResponse(answer="2", raw_output="2")

    AgentRegistry.register("review_fixture", Subject)
    config = ExperimentConfig(
        run_id="replayed",
        output_dir=str(store.root / "replayed"),
        agent_name="review_fixture",
        agent_version="1",
        benchmark_name="review_cases",
        benchmark_config={"results_dir": str(store.root), "freeze_id": frozen["id"]},
        scorer_name="exact_match",
    )
    for _ in range(2):
        runner = Runner(config)
        try:
            runner.setup()
            runner.run()
        finally:
            runner.teardown()
    assert tasks_seen == [case["id"]]
    records = [
        json.loads(line)
        for line in (store.root / "replayed/replayed.jsonl").read_text().splitlines()
    ]
    assert records[0]["ground_truth"] == SENTINEL
    assert records[0]["score"] == 0
    assert ReviewCasesBenchmark.validate_experiment_config(config) == []
    config.scorer_name = "numeric"
    assert ReviewCasesBenchmark.validate_experiment_config(config) == [
        "review_cases must use the frozen scorer_name"
    ]


def test_private_freeze_restore_preserves_reviews_and_scoring(workspace, tmp_path):
    store, source = workspace
    _, _, accepted = complete(store, source)
    case = store.create_case(
        name="Complete",
        source=source,
        review_id=accepted["accepted_id"],
        request_id="case",
    )
    frozen = store.freeze(
        name="Complete", members=[{"id": case["id"], "version": 1}], request_id="freeze"
    )
    private = store.frozen(frozen["id"], scoring=True)
    assert (
        private["reviews"][accepted["accepted_id"]]["rubric_id"] in private["rubrics"]
    )
    restored = ReviewWorkspace(tmp_path / "restored")
    bundle = {"id": frozen["id"], "content": private}
    assert restored.restore_frozen(bundle=bundle, request_id="restore") == frozen
    assert restored.frozen(frozen["id"], scoring=True) == private
    private["cases"][0]["ground_truth"] = "tampered"
    with pytest.raises(ReviewConflict):
        restored.restore_frozen(bundle=bundle, request_id="tampered")


def test_case_edit_and_archive_keep_history_and_private_binding(workspace):
    store, source = workspace
    case = store.create_case(name="Original", source=source, request_id="case")
    result = store.revise_case(
        case_id=case["id"],
        expected_version=1,
        name="Edited",
        problem="Different public input",
        archived=True,
        request_id="edit",
    )
    assert result["version"] == 2 and result["archived"] is True
    assert [c["name"] for c in store.case_history(case_id=case["id"])] == [
        "Original",
        "Edited",
    ]
    assert SENTINEL not in json.dumps(store.case_history(case_id=case["id"]))
    with pytest.raises(ReviewConflict):
        store.revise_case(
            case_id=case["id"],
            expected_version=1,
            name="Stale",
            problem="Q",
            archived=False,
            request_id="bad",
        )


def test_unknown_historical_scorer_settings_require_explicit_admission(workspace):
    store, _ = workspace
    path = store.root / "run.jsonl"
    record = json.loads(path.read_text())
    del record["scorer_config"]
    path.write_text(json.dumps(record) + "\n")
    source = store.observe(run_id="run")["items"][0]["source"]
    with pytest.raises(ValueError, match="scorer settings"):
        store.create_case(name="Missing settings", source=source, request_id="unknown")
    case = store.create_case(
        name="Declared new regression",
        source=source,
        scorer_config={},
        request_id="declared",
    )
    assert case["scorer_name"] == "exact_match"


def test_retained_scorer_settings_cannot_be_silently_overridden(workspace):
    store, source = workspace
    with pytest.raises(ReviewConflict, match="scorer_config"):
        store.create_case(
            name="Conflicting scorer",
            source=source,
            scorer_config={"tolerance": 0.1},
            request_id="conflict",
        )
    assert store.list_cases() == []


def test_queue_reads_each_source_run_once_and_retains_requested_order(
    workspace, monkeypatch
):
    from alphadiana.results.review import evidence

    store, _source = workspace
    path = store.root / "run.jsonl"
    record = json.loads(path.read_text())
    path.write_text(
        path.read_text() + json.dumps({**record, "task_id": "second"}) + "\n"
    )
    sources = [r["source"] for r in store.observe(run_id="run")["items"]]
    calls = []
    original = evidence.rows

    def counted(root, run_id):
        calls.append(run_id)
        return original(root, run_id)

    monkeypatch.setattr(evidence, "rows", counted)
    rubric = store.put_rubric(definition=definition(), request_id="rubric")
    q = store.create_queue(
        name="Reverse order",
        rubric_id=rubric["id"],
        sources=list(reversed(sources)),
        request_id="queue",
    )
    assert calls == ["run"]
    assert (
        store.queue_item(queue_id=q["id"], position=0)["evidence"]["task_id"]
        == "second"
    )


def test_queue_snapshot_size_limit_fails_before_persistence(workspace, monkeypatch):
    from alphadiana.results.review import workspace as module

    store, source = workspace
    rubric = store.put_rubric(definition=definition(), request_id="rubric")
    path = store.root / "run.jsonl"
    record = json.loads(path.read_text())
    record["raw_output"] = "x" * 2000
    path.write_text(json.dumps(record) + "\n")
    source = store.observe(run_id="run")["items"][0]["source"]
    monkeypatch.setattr(module, "MAX_CONTENT_BYTES", 512)
    with pytest.raises(ValueError, match="snapshot size"):
        store.create_queue(
            name="Too large",
            rubric_id=rubric["id"],
            sources=[source],
            request_id="queue",
        )
    assert store.list_queues() == []
