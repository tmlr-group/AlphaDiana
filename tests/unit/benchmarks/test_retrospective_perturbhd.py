"""Protocol and startup-status regressions; live release evidence is separate."""

import json
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.retrospective_perturbhd.benchmark import (
    RetrospectivePerturbHD,
)
from alphadiana.harness.apollo_bio_db_on.agent import StartupCheckComplete
from alphadiana.harness.base import AgentResponse


def config(**changes):
    return SimpleNamespace(
        **{
            "scorer_name": "retrospective_perturbhd",
            "agent_name": "apollo_bio_db_on",
            "num_samples": 1,
            "task_retries": 0,
            "redo_all": False,
            "max_concurrent": 1,
            **changes,
        }
    )


def test_protocol_requires_its_real_subject_and_scorer():
    cls = RetrospectivePerturbHD
    assert cls.validate_experiment_config(config()) == []
    assert cls.validate_experiment_config(config(scorer_name="exact_match"))
    assert cls.validate_experiment_config(config(agent_name="pi"))


@pytest.mark.parametrize(
    "change",
    [
        {"num_samples": 2},
        {"task_retries": 1},
        {"redo_all": True},
        {"max_concurrent": 2},
    ],
)
def test_protocol_rejects_unapproved_repeat_or_concurrency(change):
    assert RetrospectivePerturbHD.validate_experiment_config(config(**change))


def test_public_task_drops_private_manifest_and_ground_truth():
    task = BenchmarkTask(
        "K562-split-1",
        json.dumps({"cell_line": "K562"}),
        {"private": True},
        {"retrospective_manifest": "/private/labels"},
    )
    public = RetrospectivePerturbHD().public_task(task)
    assert public.problem == task.problem
    assert public.ground_truth is None and public.metadata == {}


def test_startup_cutoff_retains_partial_response_without_score():
    response = AgentResponse(
        answer=None,
        finish_reason="startup_only",
        metadata={"startup_only": {"path": "/evidence", "sha256": "a" * 64}},
    )
    error = StartupCheckComplete(response)
    assert error.partial_response is response
    assert error.partial_response.answer is None
    assert "remaining Hallmarks were not executed" in str(error)


def test_recipe_uses_public_scorer_factory_and_installed_subject_version(
    tmp_path, monkeypatch
):
    import runpy
    import sys
    from importlib.metadata import version
    from pathlib import Path

    import alphadiana as ad
    from alphadiana.api import AgentSpec, DatasetSpec
    from alphadiana.scorer.base import ScorerSpec

    recipe = runpy.run_path(
        str(Path(__file__).resolve().parents[3] / "examples/bio/run_db_on.py")
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    archive = SimpleNamespace(
        path=manifest,
        deployment=tmp_path / "deployment.yaml",
        files={"deployment": SimpleNamespace(sha256="a" * 64)},
    )
    observed = []

    class Runner:
        def compute(self, *, agent, data, scorer):
            assert isinstance(agent, AgentSpec) and agent.version == version(
                "alphaapollo"
            )
            assert (
                isinstance(data, DatasetSpec) and data.name == "retrospective_perturbhd"
            )
            assert (
                isinstance(scorer, ScorerSpec)
                and scorer.name == "retrospective_perturbhd"
            )
            observed.append(agent)
            raise RuntimeError(
                "Evaluation produced no valid scored results; evidence: unit-only"
            )

    monkeypatch.setattr(ad, "runner", lambda **kwargs: Runner())
    monkeypatch.setitem(recipe["main"].__globals__, "Archive", lambda *args: archive)
    monkeypatch.setitem(
        recipe["main"].__globals__,
        "check_startup",
        lambda *args: {"status": "unit-only"},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_db_on.py",
            "--manifest",
            str(manifest),
            "--manifest-sha256",
            "b" * 64,
            "--startup-only",
            "--out",
            str(tmp_path / "new-output"),
        ],
    )
    recipe["main"]()
    assert len(observed) == 1


def test_startup_checker_rejects_cross_cell_seal_reuse(tmp_path, monkeypatch):
    import runpy
    from pathlib import Path

    from alphaapollo.domains.bio.db_on.inputs import sha

    recipe = runpy.run_path(
        str(Path(__file__).resolve().parents[3] / "examples/bio/run_db_on.py")
    )
    public = {"cell_line": "K562", "official_split": 1}
    episode = tmp_path / "episodes" / "H1" / "episode.json"
    episode.parent.mkdir(parents=True)
    episode.write_text("{}")
    seal = tmp_path / "startup.json"
    seal.write_text(
        json.dumps(
            {
                "status": "startup_only_unscored",
                "public": public,
                "deployment_sha256": "a" * 64,
                "episodes": {"H1": sha(episode)},
            }
        )
    )
    cells = ["K562", "RPE1", "HepG2", "Jurkat"]
    records = [
        {
            "task_id": f"{cell}-split-1",
            "problem": json.dumps({"cell_line": cell, "official_split": 1}),
            "score_status": "invalid",
            "score": None,
            "correct": None,
            "error": {"error_type": "StartupCheckComplete"},
            "metadata": {"startup_only": {"path": str(seal), "sha256": sha(seal)}},
        }
        for cell in cells
    ]
    archive = SimpleNamespace(
        cells={cell: SimpleNamespace(hallmarks=["H1"]) for cell in cells},
        files={"deployment": SimpleNamespace(sha256="a" * 64)},
        public=lambda cell, split: {"cell_line": cell, "official_split": split},
    )
    globals_ = recipe["check_startup"].__globals__
    monkeypatch.setitem(
        globals_, "Artifacts", lambda _: SimpleNamespace(records=lambda: records)
    )
    monkeypatch.setitem(globals_, "read_episode", lambda *args: None)
    with pytest.raises(ValueError, match="invalid startup cutoff"):
        recipe["check_startup"](archive, tmp_path, cells, [1])
    records[:] = records[:1]
    assert recipe["check_startup"](archive, tmp_path, ["K562"], [1])["units"] == 1
