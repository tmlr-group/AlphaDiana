"""Leak-resistant Bio ranking grading primitives."""

from importlib import import_module

__all__ = [
    "AggregateMetrics",
    "AggregateRunner",
    "BioGradingConfig",
    "BioSandboxConfig",
    "CandidateKey",
    "EvaluationBudgetExhausted",
    "EvaluationKey",
    "EvaluationSandboxError",
    "EvaluationSandboxUnavailable",
    "FinalEvaluationBundle",
    "FinalEvaluationResult",
    "PodmanEvaluationSandbox",
    "PodmanRankingValidator",
    "PerturbHDEvaluation",
    "PhenotypeMetrics",
    "PerturbHDMetricConfig",
    "RankingRow",
    "RankingSubmission",
    "TestAlreadyConsumed",
    "TestOnceLedger",
    "ValidationBudget",
    "evaluate_perturb_hd",
    "evaluate_perturb_hd_details",
    "evaluate_validation",
    "load_packaged_bio_grading_config",
    "run_aggregate",
]

_EXPORTS = {
    "FinalEvaluationBundle": ".bundle",
    "FinalEvaluationResult": ".bundle",
    "evaluate_validation": ".bundle",
    "BioGradingConfig": ".config",
    "BioSandboxConfig": ".config",
    "PerturbHDMetricConfig": ".config",
    "load_packaged_bio_grading_config": ".config",
    "EvaluationBudgetExhausted": ".ledger",
    "TestAlreadyConsumed": ".ledger",
    "TestOnceLedger": ".ledger",
    "ValidationBudget": ".ledger",
    "AggregateMetrics": ".metrics",
    "PerturbHDEvaluation": ".metrics",
    "PhenotypeMetrics": ".metrics",
    "evaluate_perturb_hd": ".metrics",
    "evaluate_perturb_hd_details": ".metrics",
    "CandidateKey": ".models",
    "EvaluationKey": ".models",
    "RankingRow": ".models",
    "RankingSubmission": ".models",
    "AggregateRunner": ".sandbox",
    "EvaluationSandboxError": ".sandbox",
    "EvaluationSandboxUnavailable": ".sandbox",
    "PodmanEvaluationSandbox": ".sandbox",
    "run_aggregate": ".sandbox",
    "PodmanRankingValidator": ".validator",
}


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value
