"""Bind a Ready PerturbHD task to the existing protected Bio grader."""

from __future__ import annotations

from pathlib import Path

from alphadiana.scorer.bio import (
    BioGradingConfig,
    FinalEvaluationBundle,
    PodmanRankingValidator,
    TestOnceLedger,
)

from .contracts import PerturbHDEvaluatorBinding, load_contract
from .dataloader import PerturbHDTask


def build_validation_evaluator(
    task: PerturbHDTask,
    evaluator_binding_path: Path,
    *,
    config: BioGradingConfig,
) -> PodmanRankingValidator:
    """Build the bounded validation adapter after checking the protected binding."""

    binding = _verified_binding(task, evaluator_binding_path, config)
    return PodmanRankingValidator(
        sandbox=config.sandbox.build(image=binding.image_reference),
        budget=config.validation_budget(),
        evaluation_index=task.package.evaluation_index,
        token_to_key=dict(zip(task.row_tokens, task.package.evaluation_index, strict=True)),
    )


def build_final_evaluator(
    task: PerturbHDTask,
    evaluator_binding_path: Path,
    ledger_root: Path,
    *,
    config: BioGradingConfig,
) -> FinalEvaluationBundle:
    """Build the test-once final evaluator after checking the protected binding."""

    binding = _verified_binding(task, evaluator_binding_path, config)
    return FinalEvaluationBundle(
        runner=config.sandbox.build(image=binding.image_reference),
        ledger=TestOnceLedger(Path(ledger_root)),
        scope=f"{task.package.digest}+{binding.digest}",
        evaluation_index=task.package.evaluation_index,
    )


def _verified_binding(
    task: PerturbHDTask,
    path: Path,
    config: BioGradingConfig,
) -> PerturbHDEvaluatorBinding:
    if not isinstance(task, PerturbHDTask):
        raise TypeError("task must be a PerturbHDTask")
    if not isinstance(config, BioGradingConfig):
        raise TypeError("config must be a BioGradingConfig")
    if (
        task.package.budget_fraction != config.metrics.budget_fraction
        or task.package.fdr_target != config.metrics.fdr_target
    ):
        raise ValueError("task metrics do not match the packaged Bio grading config")
    binding = load_contract(Path(path), PerturbHDEvaluatorBinding)
    if binding.digest != task.freeze_unit.evaluator_binding_digest:
        raise ValueError("evaluator binding does not match the Ready freeze")
    if binding.evaluator_contract_digest != task.package.evaluator_contract_digest:
        raise ValueError("evaluator binding does not match the task contract")
    if binding.grading_config_digest != config.digest:
        raise ValueError("evaluator binding does not match the Bio grading config")
    return binding


__all__ = ["build_final_evaluator", "build_validation_evaluator"]
