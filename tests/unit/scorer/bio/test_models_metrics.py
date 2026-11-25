from __future__ import annotations

import math

import pytest

from alphadiana.data_preprocess.bio.task_package import CandidateKey
from alphadiana.scorer.bio import (
    EvaluationKey,
    RankingSubmission,
    evaluate_perturb_hd,
    evaluate_perturb_hd_details,
)


def test_evaluation_key_is_the_task_package_candidate_key() -> None:
    assert EvaluationKey is CandidateKey


INDEX = tuple(EvaluationKey(f"g{i}", "p") for i in range(4))


def rows(scores=(4.0, 3.0, 2.0, 1.0)):
    return [
        {"pert": key.pert, "pheno": key.pheno, "hit_score": score}
        for key, score in zip(INDEX, scores, strict=True)
    ]


def test_submission_requires_exact_index_and_reorders_to_frozen_order():
    submission = RankingSubmission.validate(reversed(rows()), INDEX)
    assert [row.key for row in submission.rows] == list(INDEX)

    with pytest.raises(ValueError, match="missing=1, extra=0"):
        RankingSubmission.validate(rows()[:-1], INDEX)
    with pytest.raises(ValueError, match="duplicate"):
        RankingSubmission.validate(rows() + rows()[:1], INDEX)


@pytest.mark.parametrize("score", [math.nan, math.inf, -math.inf])
def test_submission_rejects_non_finite_scores(score):
    bad = rows()
    bad[0]["hit_score"] = score
    with pytest.raises(ValueError, match="finite"):
        RankingSubmission.validate(bad, INDEX)


def test_recall_at_budget_uses_exact_tie_expectation():
    submission = RankingSubmission.validate(rows((1, 1, 1, 1)), INDEX)
    result = evaluate_perturb_hd(
        submission,
        {INDEX[0]: 1, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0},
        budget=0.5,
    )
    assert result.recall_at_budget == pytest.approx(0.5)


def test_budget_zero_selects_nothing_and_fdr_one_is_valid():
    submission = RankingSubmission.validate(rows(), INDEX)
    result = evaluate_perturb_hd(
        submission,
        {INDEX[0]: 1, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0},
        budget=0.0,
        fdr=1.0,
    )
    assert result.recall_at_budget == 0.0
    assert result.recall_at_fdr == 1.0


def test_retrospective_recall_at_fdr_checks_all_cutoffs():
    submission = RankingSubmission.validate(rows(), INDEX)
    result = evaluate_perturb_hd(
        submission,
        {INDEX[0]: 1, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0},
        budget=0.25,
        fdr=1 / 3,
    )
    assert result.recall_at_budget == 0.5
    assert result.recall_at_fdr == 1.0


def test_tie_monte_carlo_is_seeded():
    submission = RankingSubmission.validate(rows((1, 1, 1, 1)), INDEX)
    labels = {INDEX[0]: 1, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0}
    first = evaluate_perturb_hd(submission, labels, tie_permutations=100, seed=7)
    second = evaluate_perturb_hd(submission, labels, tie_permutations=100, seed=7)
    assert first == second


def test_fdr_tie_rng_matches_upstream_group_permutation_golden():
    submission = RankingSubmission.validate(rows((1, 1, 1, 1)), INDEX)
    result = evaluate_perturb_hd(
        submission,
        {INDEX[0]: 1, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0},
        fdr=0.2,
        tie_permutations=1,
        seed=1,
    )
    assert result.recall_at_fdr == 1.0


def test_fdr_multiple_tie_groups_consume_rng_in_ascending_score_order():
    submission = RankingSubmission.validate(rows((2, 2, 1, 1)), INDEX)
    result = evaluate_perturb_hd(
        submission,
        {INDEX[0]: 0, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0},
        fdr=0.2,
        tie_permutations=1,
        seed=2,
    )
    assert result.recall_at_fdr == 1.0


def test_fdr_shared_rng_uses_lexical_phenotype_order():
    index = tuple(
        EvaluationKey(pert, pheno)
        for pheno, perts in (("z", ("z1", "z2", "z3")), ("a", ("a1", "a2")))
        for pert in perts
    )
    submission = RankingSubmission.validate(
        [{"pert": key.pert, "pheno": key.pheno, "hit_score": 1.0} for key in index],
        index,
    )
    labels = {key: value for key, value in zip(index, (0, 0, 1, 0, 1), strict=True)}
    result = evaluate_perturb_hd(
        submission,
        labels,
        fdr=0.2,
        tie_permutations=1,
        seed=1,
    )
    assert result.recall_at_fdr == 0.0


def test_fdr_metadata_averages_only_trials_with_a_valid_cutoff():
    submission = RankingSubmission.validate(rows((1, 1, 1, 1)), INDEX)
    result = evaluate_perturb_hd_details(
        submission,
        {INDEX[0]: 1, INDEX[1]: 1, INDEX[2]: 0, INDEX[3]: 0},
        fdr=0.25,
        tie_permutations=4,
        seed=2,
    )
    phenotype = result.per_phenotype["p"]
    assert phenotype.recall_at_fdr == 0.5
    assert phenotype.realized_fdr == 0.0
    assert phenotype.n_selected == pytest.approx(4 / 3)
