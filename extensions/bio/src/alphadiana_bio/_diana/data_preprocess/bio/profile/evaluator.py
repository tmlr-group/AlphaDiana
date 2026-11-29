"""Bind a frozen ProfileTaskPackage to the protected profile evaluator."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from alphadiana.scorer.bio import (
    BioProfileGradingConfig,
    FinalProfileEvaluationBundle,
    PodmanEvaluationSandbox,
    ProfileEvaluationResponse,
    ProfileSubmission,
    TestOnceLedger,
    ValidationBudget,
    evaluate_profile_validation,
)

from .contracts import (
    ProfileEvaluatorBinding,
    ProfileTaskPackage,
    load_profile_contract,
)


@dataclass(frozen=True)
class PodmanProfileValidator:
    """Validate and evaluate expression-profile submissions through Podman only."""

    sandbox: PodmanEvaluationSandbox
    budget: ValidationBudget
    evaluation_index: tuple[str, ...]
    gene_axis_digest: str
    n_genes: int

    def __call__(
        self,
        predictions: ProfileSubmission | Mapping[str, Iterable[float]],
        *,
        gene_axis_digest: str | None = None,
    ) -> ProfileEvaluationResponse:
        if isinstance(predictions, ProfileSubmission):
            submission = ProfileSubmission.validate(
                predictions.profiles,
                self.evaluation_index,
                gene_axis_digest=predictions.gene_axis_digest,
                expected_gene_axis_digest=self.gene_axis_digest,
                expected_n_genes=self.n_genes,
            )
        else:
            digest = self.gene_axis_digest if gene_axis_digest is None else gene_axis_digest
            submission = ProfileSubmission.validate(
                predictions,
                self.evaluation_index,
                gene_axis_digest=digest,
                expected_gene_axis_digest=self.gene_axis_digest,
                expected_n_genes=self.n_genes,
            )
        return evaluate_profile_validation(self.sandbox, self.budget, submission)


def build_profile_validation_evaluator(
    package: ProfileTaskPackage,
    evaluator_binding_path: Path,
    *,
    config: BioProfileGradingConfig,
) -> PodmanProfileValidator:
    """Build the bounded validation adapter after checking the protected binding."""
    binding = _verified_binding(
        package,
        evaluator_binding_path,
        config,
        expected_split="val",
    )
    return PodmanProfileValidator(
        sandbox=config.sandbox.build(image=binding.image_reference),
        budget=config.validation_budget(),
        evaluation_index=package.evaluation_index,
        gene_axis_digest=package.gene_axis_digest,
        n_genes=package.n_genes,
    )


def build_profile_final_evaluator(
    package: ProfileTaskPackage,
    evaluator_binding_path: Path,
    ledger_root: Path,
    *,
    config: BioProfileGradingConfig,
) -> FinalProfileEvaluationBundle:
    """Build the test-once final evaluator after checking the protected binding."""
    binding = _verified_binding(
        package,
        evaluator_binding_path,
        config,
        expected_split="test",
    )
    return FinalProfileEvaluationBundle(
        runner=config.sandbox.build(image=binding.image_reference),
        ledger=TestOnceLedger(Path(ledger_root)),
        scope=f"{package.digest}+{binding.digest}",
        evaluation_index=package.evaluation_index,
        gene_axis_digest=package.gene_axis_digest,
        n_genes=package.n_genes,
    )


def _verified_binding(
    package: ProfileTaskPackage,
    path: Path,
    config: BioProfileGradingConfig,
    *,
    expected_split: Literal["val", "test"],
) -> ProfileEvaluatorBinding:
    if not isinstance(package, ProfileTaskPackage):
        raise TypeError("package must be a ProfileTaskPackage")
    if not isinstance(config, BioProfileGradingConfig):
        raise TypeError("config must be a BioProfileGradingConfig")
    if package.split != expected_split:
        raise ValueError(
            f"profile evaluator stage requires split={expected_split!r}; got {package.split!r}"
        )
    if package.top_k_de != config.metrics.top_k_de or package.des_status != config.metrics.des_status:
        raise ValueError("task metrics do not match the packaged Bio profile grading config")
    binding = load_profile_contract(Path(path), ProfileEvaluatorBinding)
    if binding.unit_id != package.unit_id:
        raise ValueError("evaluator binding unit_id does not match the task package")
    if binding.task_package_digest != package.digest:
        raise ValueError("evaluator binding does not match the task package digest")
    if binding.evaluator_contract_digest != package.evaluator_contract_digest:
        raise ValueError("evaluator binding does not match the evaluator contract")
    if binding.grading_config_digest != config.digest:
        raise ValueError("evaluator binding does not match the profile grading config")
    if binding.gene_axis_digest != package.gene_axis_digest:
        raise ValueError("evaluator binding does not match the task gene_axis_digest")
    return binding


__all__ = [
    "PodmanProfileValidator",
    "build_profile_final_evaluator",
    "build_profile_validation_evaluator",
]
