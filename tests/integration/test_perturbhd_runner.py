"""Full local Bio pipeline on constructed inputs, never real K562 labels."""

import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest
from click.testing import CliRunner

from alphadiana.analysis.export import ReportGenerator
from alphadiana.benchmarks.bio.score_artifact import CandidateScores
from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
from alphadiana.harness.direct_bio.agent import DirectBioAgent
from alphadiana.results.artifacts import Artifacts
from alphadiana.scorer.bio import evaluate_perturb_hd
from alphadiana.workflows.bio_example import create_fixture, run_fixture, write_json


@pytest.fixture
def fixture(tmp_path):
    return create_fixture(tmp_path / "fixture", full_candidate_coverage=True)


def task(fixture):
    return PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]


def agent_answer(fixture, mode="artifact"):
    agent = DirectBioAgent()
    artifact_by_mode = {
        "artifact": fixture["captured"],
        "gears": fixture["captured_gears"],
        "celloracle": fixture["celloracle"],
        "gwas_prior": fixture["gwas_prior"],
    }
    artifacts_cfg = (
        {"artifacts": {fixture["public"].unit_id: artifact_by_mode[mode]}}
        if mode in artifact_by_mode
        else {}
    )
    agent.setup(
        {
            "mode": mode,
            **artifacts_cfg,
        }
    )
    return agent.solve(PerturbHDBenchmark().public_task(task(fixture)))


@pytest.mark.parametrize(
    "mode", ["train_mean", "gears", "artifact", "celloracle", "gwas_prior"]
)
def test_same_task_and_native_metric_for_both_methods(fixture, mode):
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    response = agent_answer(fixture, mode)
    score = scorer.score(task(fixture), response)
    artifact = CandidateScores.model_validate_json(response.answer)
    labels = json.loads((fixture["root"] / "private/labels.json").read_text())
    expected = evaluate_perturb_hd(
        artifact.submission(fixture["public"]),
        {(r["pert"], r["pheno"]): r["hit"] for r in labels["rows"]},
    )
    assert score.correct is None and score.score == expected.recall_at_budget
    assert score.metadata["metrics"]["recall_at_fdr"] == expected.recall_at_fdr
    assert len(artifact.scores) == 40 and "GENE19" in artifact.candidate_ids


def test_python_api_persists_reopens_rescores_and_reports_without_labels(
    tmp_path, caplog
):
    results = run_fixture(tmp_path / "api")
    for path in results.values():
        artifacts = Artifacts(Path(path))
        rows = artifacts.records()
        assert len(rows) == 1 and rows[0]["score_status"] == "valid_scored"
        assert rows[0]["correct"] is None and rows[0]["ground_truth"].startswith(
            "bio-answer:"
        )
        assert "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in json.dumps(rows)
        assert "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in json.dumps(
            artifacts.manifest()
        )
        summary = ReportGenerator().generate(artifacts.store)
        assert (
            summary.accuracy is None
            and summary.benchmark_metrics["recall_at_budget"]["count"] == 1
        )
        assert "Accuracy" not in ReportGenerator().to_markdown(summary)
        scorer = PerturbHDScorer()
        scorer.setup({"allow_constructed_fixtures": True})
        rescored = artifacts.rescore(scorer)
        assert rescored.records()[0]["score"] == rows[0]["score"]
        assert "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in rescored.path.read_text()
    assert "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in caplog.text


@pytest.mark.parametrize("mode", ["train_mean", "artifact", "celloracle", "gwas_prior"])
def test_real_cli_runs_and_prints_recall_without_accuracy(fixture, mode):
    from alphacore_cli.evaluation.commands import main

    result = CliRunner().invoke(main, ["run", str(fixture["recipes"][mode])])
    assert result.exit_code == 0, result.output
    assert (
        "recall_at_budget" in result.output
        and "Accuracy:" not in result.output
        and "Pass@" not in result.output
    )


def test_public_projection_contains_no_evaluator_binding(fixture):
    private = task(fixture)
    public = PerturbHDBenchmark().public_task(private)
    text = json.dumps(asdict(public))
    assert public.ground_truth is None and public.metadata == {}
    assert "bio_manifest" not in text and "labels.json" not in text
    assert "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in text


@pytest.mark.parametrize(
    "change", ["missing", "order", "nonfinite", "identity", "capability"]
)
def test_invalid_saved_artifacts_never_produce_a_valid_result(fixture, change):
    path = fixture["root"] / "captured-state.json"
    raw = json.loads(path.read_text())
    if change == "missing":
        raw["scores"].pop()
    if change == "order":
        raw["scores"].reverse()
    if change == "nonfinite":
        raw["scores"][0]["hit_score"] = "NaN"
    if change == "identity":
        raw["task_digest"] = "sha256:" + "b" * 64
    if change == "capability":
        raw["method"]["kind"] = "unrecognized_model"
    fixture["captured"] = write_json(path, raw)
    with pytest.raises(ValueError):
        agent_answer(fixture)


def test_changed_manifest_and_ungranted_fixture_evaluation_stop_early(fixture):
    scorer = PerturbHDScorer()
    scorer.setup({})
    with pytest.raises(ValueError, match="explicitly enabled"):
        scorer.validate_task(task(fixture))
    (fixture["root"] / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="changed JSON evidence"):
        task(fixture)


def test_bio_registration_does_not_eagerly_import_optional_science():
    code = """
import importlib.abc,sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self,name,*args):
        if name.split('.')[0] in {'numpy','pydantic','anndata','scipy','alphaapollo'}:
            raise AssertionError(name)
sys.meta_path.insert(0,Guard())
import alphadiana.benchmarks.perturbhd.benchmark
import alphadiana.benchmarks.perturbhd.scorer
import alphadiana.harness.direct_bio.agent
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_exported_default_analysis_uses_named_continuous_metrics(tmp_path):
    import alphadiana as ad

    results = run_fixture(tmp_path / "analysis")
    report = ad.analyzer(list(results.values())).compute()
    text = json.dumps(report)
    assert (
        "recall_at_budget" in text
        and "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in text
    )
    summary = report["analyses"]["execution"]["tables"]["performance"]
    assert all(r["accuracy"] is None for r in summary)


def test_changed_method_does_not_reuse_a_completed_baseline(tmp_path):
    import yaml

    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.config.validator import ConfigValidator

    root = tmp_path / "checkpoint"
    run_fixture(root)
    config = ExperimentConfig.from_yaml(str(root / "train_mean.yaml"))
    saved = yaml.safe_load((root / "artifact.yaml").read_text())
    config.agent_config = saved["agent"]["config"]
    errors = ConfigValidator().validate(config)
    assert any("method or artifact binding changed" in e for e in errors)


def test_changed_score_values_refuse_reuse_even_with_unchanged_declared_ids(tmp_path):
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.config.validator import ConfigValidator

    root = tmp_path / "content-resume"
    run_fixture(root)
    config = ExperimentConfig.from_yaml(str(root / "artifact.yaml"))
    binding = next(iter(config.agent_config["artifacts"].values()))
    value = json.loads(Path(binding["path"]).read_bytes())
    value["scores"][0]["hit_score"] += 0.1
    for name in ("path", "reference_path"):
        path = Path(binding[name])
        path.chmod(0o600)
        path.write_text(json.dumps(value))
    errors = ConfigValidator().validate(config)
    assert any("method or artifact binding changed" in error for error in errors)


def test_failed_saved_method_is_retained_without_a_scientific_zero(fixture):
    import alphadiana as ad

    missing = {
        "path": str(fixture["root"] / "absent.json"),
        "sha256": "sha256:" + "a" * 64,
    }
    with pytest.raises(RuntimeError, match="Strict report failed"):
        ad.runner(
            run_id="failed-method",
            output_dir=str(fixture["root"] / "results"),
            max_concurrent=1,
            num_samples=1,
            task_retries=0,
            strict_report=True,
        ).compute(
            data=ad.dataset("perturbhd", manifest=fixture["manifest"]),
            agent=ad.agent(
                "direct_bio",
                version="v1",
                mode="artifact",
                artifacts={fixture["public"].unit_id: missing},
            ),
            scorer=ad.scorer.create("perturbhd", allow_constructed_fixtures=True),
        )
    artifacts = Artifacts(fixture["root"] / "results/failed-method.jsonl")
    row = artifacts.records()[0]
    assert (
        row["score"] is None
        and row["correct"] is None
        and row["score_status"] != "valid_scored"
    )
    report = ReportGenerator().generate(artifacts.store)
    assert report.mean_score is None and report.accuracy is None


def test_packaged_bio_schemas_match_runtime_models():
    from alphadiana.benchmarks.bio.schema_export import snapshots

    for path, text in snapshots().items():
        assert json.loads(path.read_text()) == json.loads(text)


def test_a_saved_method_cannot_claim_the_baseline_name_with_other_scores(fixture):
    response = agent_answer(fixture)
    raw = json.loads(response.answer)
    raw["method"] = {
        "kind": "baseline",
        "name": "train_mean",
        "source_revision": "train-mean-v1",
    }
    response.answer = json.dumps(raw)
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    with pytest.raises(ValueError, match="TRAIN-mean protocol"):
        scorer.score(task(fixture), response)


def test_invalid_private_input_is_not_reflected_in_validation_errors(fixture):
    canary = "PRIVATE_INPUT_CANARY_NEVER_ECHO"
    path = fixture["root"] / "manifest.json"
    raw = json.loads(path.read_text())
    raw["private_labels"] = canary
    reference = write_json(path, raw)
    with pytest.raises(ValueError) as error:
        PerturbHDBenchmark().load_tasks({"manifest": reference})
    assert canary not in str(error.value)
    agent = DirectBioAgent()
    with pytest.raises(ValueError) as error:
        agent.setup(
            {
                "mode": "artifact",
                "artifacts": {"a": {"path": canary, "sha256": "invalid"}},
            }
        )
    assert canary not in str(error.value)


def test_artifact_identity_and_solve_share_the_same_admitted_values(fixture):
    binding = fixture["captured"]
    agent = DirectBioAgent()
    config = {"mode": "artifact", "artifacts": {fixture["public"].unit_id: binding}}
    agent.setup(config)
    identity = agent.execution_identity()
    original = CandidateScores.model_validate_json(Path(binding["path"]).read_bytes())
    changed = original.model_dump(mode="json")
    changed["scores"][0]["hit_score"] += 1
    for key in ("path", "reference_path"):
        path = Path(binding[key])
        path.chmod(0o600)
        path.write_text(json.dumps(changed))
    result = agent.solve(task(fixture))
    assert CandidateScores.model_validate_json(result.answer) == original
    assert agent.execution_identity() == identity
    fresh = DirectBioAgent()
    fresh.setup(config)
    assert fresh.execution_identity() != identity


def test_private_label_snapshot_preserves_the_exact_scored_bytes(fixture):
    manifest = json.loads(Path(fixture["manifest"]["path"]).read_bytes())
    binding = manifest["tasks"][0]["evaluator"]["labels"]
    raw = (
        Path(binding["path"])
        .read_text()
        .replace("{", '{"unused_numeric_metadata":0.10000000000000001,', 1)
        .encode()
    )
    for key in ("path", "reference_path"):
        path = Path(binding[key])
        path.chmod(0o600)
        path.write_bytes(raw)
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    score = scorer.score(task(fixture), agent_answer(fixture))
    assert Path(score.metadata["fixture_label_reference"]).read_bytes() == raw
    assert "unused_numeric_metadata" not in json.dumps(score.metadata)


def test_gwas_prior_uses_only_explicit_trait_evidence(fixture):
    evidence_digest = fixture["gwas_prior"]["sha256"]
    fixture["gwas_prior"]["sha256"] = "sha256:" + "0" * 64
    artifact = CandidateScores.model_validate_json(
        agent_answer(fixture, "gwas_prior").answer
    )
    target, unmapped = fixture["public"].target_ids
    scores = {(row.pert, row.pheno): row.hit_score for row in artifact.scores}
    assert artifact.method.kind == "gwas_prior"
    assert artifact.method.evidence_sha256 == evidence_digest
    assert artifact.method.covered_candidates_by_target == {target: 2, unmapped: 0}
    assert scores["GENE04", target] == 0.8
    assert scores["GENE00", target] == 0.0
    assert scores["GENE19", target] < scores["GENE00", target]
    assert len({scores[c, unmapped] for c in artifact.candidate_ids}) == 1


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        ({"task_digest": "sha256:" + "0" * 64}, "task digest"),
        ({"synthetic": False}, "invalid synthetic GWAS prior"),
        ({"synthetic": 1}, "invalid synthetic GWAS prior"),
        ({"trait_by_target": {"UNKNOWN": "SYNTHETIC_TRAIT_A"}}, "outside the task"),
    ],
)
def test_gwas_prior_rejects_invalid_evidence(fixture, edit, message):
    ref = fixture["gwas_prior"]
    raw = json.loads(Path(ref["path"]).read_text())
    fixture["gwas_prior"] = write_json(Path(ref["path"]), {**raw, **edit})
    with pytest.raises(ValueError, match=message):
        agent_answer(fixture, "gwas_prior")


@pytest.mark.parametrize(
    "damage", ["overcount", "undercount", "missing_target", "outside_range"]
)
def test_saved_gwas_prior_must_match_scores(fixture, damage):
    response = agent_answer(fixture, "gwas_prior")
    raw = json.loads(response.answer)
    target, unmapped = fixture["public"].target_ids
    coverage = raw["method"]["covered_candidates_by_target"]
    if damage == "overcount":
        coverage[target] = 999
    elif damage == "undercount":
        coverage[target] = 1
    elif damage == "missing_target":
        del coverage[unmapped]
    else:
        raw["scores"][0]["hit_score"] = -0.5
    response.answer = json.dumps(raw)
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    with pytest.raises(ValueError, match="GWAS prior"):
        scorer.score(task(fixture), response)


def test_gwas_prior_cannot_reuse_saved_scores(fixture):
    agent = DirectBioAgent()
    agent.setup(
        {
            "mode": "gwas_prior",
            "artifacts": {fixture["public"].unit_id: fixture["gwas_prior"]},
        }
    )
    agent.validate_resume({}, has_results=False)
    with pytest.raises(ValueError, match="new run_id"):
        agent.validate_resume({}, has_results=True)


def test_gwas_method_requires_explicit_boolean(fixture):
    raw = json.loads(agent_answer(fixture, "gwas_prior").answer)
    raw["method"]["synthetic"] = 1
    with pytest.raises(ValueError, match="synthetic must be the JSON boolean true"):
        CandidateScores.model_validate_json(json.dumps(raw))
