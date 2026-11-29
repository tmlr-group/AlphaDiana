"""Production bridge from proposal order to protected Bio ranking grading."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass

from .bundle import evaluate_validation
from .ledger import ValidationBudget
from .models import EvaluationKey, RankingSubmission
from .sandbox import PodmanEvaluationSandbox


@dataclass(frozen=True)
class PodmanRankingValidator:
    """Decode stable row tokens and evaluate them only through Podman.

    A token may identify a gene/phenotype pair, so this adapter supports the
    complete PerturbHD row index rather than assuming one score per gene.
    """

    sandbox: PodmanEvaluationSandbox
    budget: ValidationBudget
    evaluation_index: tuple[EvaluationKey, ...]
    token_to_key: Mapping[str, EvaluationKey]

    def __post_init__(self) -> None:
        if not isinstance(self.sandbox, PodmanEvaluationSandbox):
            raise TypeError("sandbox must be a PodmanEvaluationSandbox")
        index = tuple(self.evaluation_index)
        mapping = dict(self.token_to_key)
        if (
            not index
            or len(set(index)) != len(index)
            or not mapping
            or len(mapping) != len(index)
            or set(mapping.values()) != set(index)
        ):
            raise ValueError("row tokens must map one-to-one onto the frozen evaluation index")
        if any(not isinstance(token, str) or not token for token in mapping):
            raise ValueError("row tokens must be non-empty strings")
        object.__setattr__(self, "evaluation_index", index)
        object.__setattr__(self, "token_to_key", mapping)

    def __call__(self, *, ranking: tuple[str, ...]) -> Mapping[str, object]:
        if (
            len(ranking) != len(self.token_to_key)
            or len(set(ranking)) != len(ranking)
            or set(ranking) != set(self.token_to_key)
        ):
            raise ValueError("ranking must contain every frozen row token exactly once")
        size = len(ranking)
        rows = []
        for position, token in enumerate(ranking):
            key = self.token_to_key[token]
            rows.append(
                {
                    "pert": key.pert,
                    "pheno": key.pheno,
                    "hit_score": float(size - position),
                }
            )
        submission = RankingSubmission.validate(rows, self.evaluation_index)
        metrics = evaluate_validation(self.sandbox, self.budget, submission)
        receipt_payload = {
            "image": self.sandbox.image,
            "ranking": list(ranking),
            "metrics": metrics.to_wire(),
        }
        receipt = hashlib.sha256(
            json.dumps(receipt_payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return {
            **metrics.to_wire(),
            "evaluation_receipt_digest": receipt,
            "sandboxed": True,
        }


__all__ = ["PodmanRankingValidator"]
