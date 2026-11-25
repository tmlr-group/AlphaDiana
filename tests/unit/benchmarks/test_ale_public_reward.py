"""Constructed ALE reward regressions; no official evaluator execution."""

from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.ale.ale_bench import _public_search_reward


def result(accepted_count, absolute_score, *, verdict=None, allow_partial=True):
    return SimpleNamespace(
        overall_judge_result=SimpleNamespace(
            value=verdict or ("ACCEPTED" if accepted_count == 4 else "WRONG_ANSWER")
        ),
        allow_score_non_ac=allow_partial,
        overall_absolute_score=absolute_score,
        case_results=[
            SimpleNamespace(
                judge_result=SimpleNamespace(
                    value="ACCEPTED" if index < accepted_count else "WRONG_ANSWER"
                )
            )
            for index in range(4)
        ],
    )


@pytest.mark.parametrize("score_type", ["maximize", "minimize"])
def test_complete_acceptance_outranks_partial_acceptance(score_type):
    full, full_absolute = _public_search_reward(
        result(4, 100), score_type=score_type, public_seed_count=4, failure_score=-1000
    )
    partial, partial_absolute = _public_search_reward(
        result(1, 1), score_type=score_type, public_seed_count=4, failure_score=-1000
    )
    assert full >= 0.5 > partial >= 0
    assert full_absolute == 100
    assert partial_absolute == 1


@pytest.mark.parametrize("score_type", ["maximize", "minimize"])
def test_partial_reward_accounts_for_accepted_coverage(score_type):
    one, _ = _public_search_reward(
        result(1, 20), score_type=score_type, public_seed_count=4, failure_score=-1000
    )
    two, _ = _public_search_reward(
        result(2, 40), score_type=score_type, public_seed_count=4, failure_score=-1000
    )
    assert 0 < one < two < 0.5
    assert two == pytest.approx(2 * one)


@pytest.mark.parametrize("score_type", ["maximize", "minimize"])
@pytest.mark.parametrize(
    "candidate",
    [
        result(1, 0, verdict="COMPILATION_ERROR"),
        result(1, 0, verdict="INTERNAL_ERROR"),
        result(0, 0, verdict="WRONG_ANSWER"),
        result(0, 0, verdict="TIME_LIMIT_EXCEEDED"),
        result(1, 20, allow_partial=False),
    ],
    ids=["compilation-error", "internal-error", "zero-accepted", "all-timeout", "partial-disabled"],
)
def test_failed_or_disallowed_result_uses_failure_score(score_type, candidate):
    reward, absolute = _public_search_reward(
        candidate, score_type=score_type, public_seed_count=4, failure_score=-1000
    )
    assert reward == -1000
    assert absolute == candidate.overall_absolute_score


def test_partial_result_must_cover_all_declared_seeds():
    candidate = result(1, 20)
    candidate.case_results.pop()
    with pytest.raises(ValueError, match="every public seed"):
        _public_search_reward(
            candidate, score_type="minimize", public_seed_count=4, failure_score=-1000
        )
