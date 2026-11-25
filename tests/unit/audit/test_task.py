"""Public projections and frozen inputs protect the evaluation boundary."""

import pytest


def fixture_tree(tmp_path):
    root = tmp_path / "task"
    files = {
        "task.md": "Implement a store",
        "spec/requirements.json": '{"api":"contract"}',
        "evaluator/kvstore_interface.h": "public header",
        "evaluator/reference_kvstore.cc": "PRIVATE REFERENCE",
        "evaluator/tests/test.sh": "#!/bin/bash\nexit 0",
        "evaluator/tests/initial.cc": "initial test",
    }
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return root


def test_public_task_excludes_reference_and_verifier_paths(tmp_path):
    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark

    root = fixture_tree(tmp_path)
    benchmark = KvstoreBenchmark()
    task = benchmark.load_tasks(
        {"tasks": [{"id": "store", "root": str(root), "initial_tests": ["initial.cc"]}]}
    )[0]
    public = benchmark.public_task(task)
    assert public.ground_truth is None
    assert "kvstore_inputs" not in public.metadata
    assert "PRIVATE REFERENCE" not in repr(public)
    assert "evaluator/kvstore_interface.h" in public.attachments
    assert public.task_id == task.task_id
    assert (
        task.metadata["kvstore_inputs"]["evaluator/reference_kvstore.cc"]
        == "PRIVATE REFERENCE"
    )
    # Loading captures bytes; subsequent changes cannot change this task's identity.
    (root / "evaluator/reference_kvstore.cc").write_text("changed")
    assert (
        task.metadata["kvstore_inputs"]["evaluator/reference_kvstore.cc"]
        == "PRIVATE REFERENCE"
    )


@pytest.mark.parametrize(
    "tests", [["../reference.cc"], ["/tmp/test"], [], ["initial.cc", "initial.cc"]]
)
def test_invalid_initial_test_selection_rejected(tmp_path, tests):
    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark

    with pytest.raises(ValueError):
        KvstoreBenchmark().load_tasks(
            {
                "tasks": [
                    {
                        "id": "x",
                        "root": str(fixture_tree(tmp_path)),
                        "initial_tests": tests,
                    }
                ]
            }
        )


def test_symlink_input_rejected(tmp_path):
    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark

    root = fixture_tree(tmp_path)
    p = root / "spec/requirements.json"
    p.unlink()
    p.symlink_to(root / "evaluator/reference_kvstore.cc")
    with pytest.raises(ValueError, match="regular|symlink"):
        KvstoreBenchmark().load_tasks(
            {"tasks": [{"id": "x", "root": str(root), "initial_tests": ["initial.cc"]}]}
        )


def test_pinned_example_loads_without_layout_translation():
    import os

    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark

    root = os.environ.get("ALPHADIANA_SKYSYNTH_ROOT")
    if not root:
        pytest.skip("Set pinned SkySynth checkout")
    task = KvstoreBenchmark().load_tasks(
        {
            "tasks": [
                {
                    "id": "real",
                    "root": str(
                        __import__("pathlib").Path(root)
                        / "skydiscover/synthesize/examples/single-machine-kvstore"
                    ),
                    "initial_tests": ["crash_durability.cc"],
                }
            ]
        }
    )[0]
    assert task.metadata["kvstore_initial_tests"] == ["crash_durability.cc"]
    assert "evaluator/kvstore_interface.h" in task.attachments


def test_seed_task_requests_copy_before_exploration(tmp_path):
    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark

    root = fixture_tree(tmp_path)
    seed = tmp_path / "seed.cc"
    seed.write_text("candidate")
    task = KvstoreBenchmark().load_tasks(
        {
            "tasks": [
                {
                    "id": "seed",
                    "root": str(root),
                    "initial_tests": ["initial.cc"],
                    "initial_candidate": str(seed),
                }
            ]
        }
    )[0]
    assert task.problem.startswith(
        "For this initial evaluation, your only job is to copy"
    )
    assert "cp attachments/initial_candidate.cc candidate.cc" in task.problem
    assert "Diana runs the original tests" in task.problem


def test_contract_areas_follow_the_fixed_rule_verbatim():
    import json

    from alphadiana.benchmarks.skysynth_kvstore.benchmark import contract_areas

    spec = {
        "title": "not an area",
        "api": {
            "operations": ["Read: read a key.", "Delete: Delete a key from the store."],
            "semantics": "Keys are opaque.",
        },
        "concurrency": "Thread-safe.",
        "consistency_and_recovery": {"checkpointing": "Checkpoint() persists state."},
        "memory_constraint": {
            "_comment": "skipped",
            "note": "Honor the budget.",
            "gb": [],
        },
        "hardware": {"cpu": "not an area"},
    }
    assert contract_areas(json.dumps(spec)) == [
        "api.operations[0]: Read: read a key.",
        "api.operations[1]: Delete: Delete a key from the store.",
        "api.semantics: Keys are opaque.",
        "concurrency: Thread-safe.",
        "consistency_and_recovery.checkpointing: Checkpoint() persists state.",
        "memory_constraint.note: Honor the budget.",
    ]


def test_loaded_task_carries_its_contract_areas(tmp_path):
    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark

    root = fixture_tree(tmp_path)
    task = KvstoreBenchmark().load_tasks(
        {"tasks": [{"id": "store", "root": str(root), "initial_tests": ["initial.cc"]}]}
    )[0]
    assert task.metadata["audit_focus"] == ["api: contract"]
