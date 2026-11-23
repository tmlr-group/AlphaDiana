from __future__ import annotations

from alphadiana.scorer.bio import (
    EvaluationKey,
    PodmanEvaluationSandbox,
    PodmanRankingValidator,
    ValidationBudget,
)


def test_production_validator_decodes_full_rows_and_uses_podman(monkeypatch):
    seen = []

    def fake_run(self, request):
        seen.append(request)
        return {
            "schema_version": 1,
            "aggregates": {"validation": {"recall_at_budget": 0.25, "recall_at_fdr": 0.5}},
        }

    monkeypatch.setattr(PodmanEvaluationSandbox, "__call__", fake_run)
    sandbox = PodmanEvaluationSandbox("registry.example/eval@sha256:" + "a" * 64)
    index = (EvaluationKey("G1", "P1"), EvaluationKey("G1", "P2"))
    validator = PodmanRankingValidator(
        sandbox=sandbox,
        budget=ValidationBudget(1),
        evaluation_index=index,
        token_to_key={"g1:p1": index[0], "g1:p2": index[1]},
    )

    result = validator(ranking=("g1:p2", "g1:p1"))

    assert result["sandboxed"] is True
    assert result["recall_at_budget"] == 0.25
    rows = seen[0]["submissions"]["validation"]
    assert rows == [
        {"pert": "G1", "pheno": "P1", "hit_score": 1.0},
        {"pert": "G1", "pheno": "P2", "hit_score": 2.0},
    ]
    assert validator.budget.remaining == 0
