"""Public, label-free submission contracts for Bio expression-profile grading.

This module sits alongside :mod:`alphadiana.scorer.bio.models` so that the
frozen byte digest of the existing PerturbHD ranking grader remains untouched.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence, Sized
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

_RAW_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PREFIXED_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def normalize_sha256_digest(digest: str, *, field_name: str = "digest") -> str:
    """Normalize a raw 64-hex or ``sha256:``-prefixed digest to ``sha256:<hex>``."""
    if not isinstance(digest, str):
        raise TypeError(f"{field_name} must be a string")
    if _PREFIXED_SHA256_RE.fullmatch(digest) is not None:
        return digest
    if _RAW_SHA256_RE.fullmatch(digest) is not None:
        return f"sha256:{digest}"
    raise ValueError(f"{field_name} must be a 64-character lowercase hex SHA-256 digest")


def compute_gene_axis_digest(gene_names: Iterable[str]) -> str:
    """Compute the canonical SHA-256 digest of an ordered gene-name axis.

    Follows the ``state_models/README.md`` convention: SHA-256 of the compact
    UTF-8 JSON array ``json.dumps(gene_names, separators=(",", ":"), ensure_ascii=False)``.
    """
    if isinstance(gene_names, (str, bytes)):
        raise TypeError("gene_names must be an iterable of strings, not a bare string")
    ordered = list(gene_names)
    if not ordered:
        raise ValueError("gene_names must not be empty")
    for gene in ordered:
        if not isinstance(gene, str) or not gene.strip():
            raise ValueError("gene_names must contain non-empty strings")
    if len(set(ordered)) != len(ordered):
        raise ValueError("gene_names must not contain duplicate gene identifiers")
    payload = json.dumps(ordered, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


@dataclass(frozen=True)
class ProfileSubmission:
    """A validated mapping from perturbation IDs to predicted expression vectors."""

    gene_axis_digest: str
    n_genes: int
    perturbation_ids: tuple[str, ...]
    profiles: Mapping[str, tuple[float, ...]]

    @classmethod
    def validate(
        cls,
        predictions: Mapping[str, Iterable[float]],
        evaluation_index: Iterable[str],
        *,
        gene_axis_digest: str,
        expected_gene_axis_digest: str,
        expected_n_genes: int | None = None,
        gene_names: Iterable[str] | None = None,
    ) -> ProfileSubmission:
        """Validate axis identity, finiteness, and exact perturbation coverage."""
        if isinstance(evaluation_index, (str, bytes)):
            raise TypeError("evaluation_index must be an iterable of perturbation IDs")
        expected_perts = tuple(evaluation_index)
        if not expected_perts:
            raise ValueError("evaluation_index must not be empty")
        for pert in expected_perts:
            if not isinstance(pert, str) or not pert.strip():
                raise ValueError("evaluation_index entries must be non-empty strings")
        if len(set(expected_perts)) != len(expected_perts):
            raise ValueError("evaluation_index contains duplicate perturbation IDs")

        if expected_n_genes is not None and (
            isinstance(expected_n_genes, bool)
            or not isinstance(expected_n_genes, int)
            or expected_n_genes <= 0
        ):
            raise ValueError("expected_n_genes must be a positive integer")

        actual_digest = normalize_sha256_digest(gene_axis_digest, field_name="gene_axis_digest")
        expected_digest = normalize_sha256_digest(
            expected_gene_axis_digest,
            field_name="expected_gene_axis_digest",
        )
        if gene_names is not None:
            if isinstance(gene_names, (str, bytes)):
                raise TypeError("gene_names must be an iterable of strings, not a bare string")
            materialized_genes = tuple(gene_names)
            computed_digest = compute_gene_axis_digest(materialized_genes)
            if computed_digest != actual_digest:
                raise ValueError("gene_names does not match declared gene_axis_digest")
            gene_count = len(materialized_genes)
            if expected_n_genes is not None and gene_count != expected_n_genes:
                raise ValueError("gene_names length does not match expected_n_genes")
            expected_n_genes = gene_count

        if actual_digest != expected_digest:
            raise ValueError("submission gene_axis_digest does not match frozen gene axis")

        if not isinstance(predictions, Mapping):
            raise TypeError("predictions must be a mapping from perturbation ID to vector")
        if any(not isinstance(key, str) or not key.strip() for key in predictions):
            raise ValueError("prediction perturbation IDs must be non-empty strings")

        expected_set = set(expected_perts)
        actual_set = set(predictions)
        if actual_set != expected_set:
            # Redact key names to avoid leaking protected deployment metadata.
            missing = len(expected_set - actual_set)
            extra = len(actual_set - expected_set)
            raise ValueError(
                "profile predictions do not exactly cover evaluation index "
                f"(missing={missing}, extra={extra})"
            )

        parsed: dict[str, tuple[float, ...]] = {}
        inferred_n_genes = expected_n_genes
        for pert in expected_perts:
            vector = _validate_profile_vector(predictions[pert], expected_len=inferred_n_genes)
            if inferred_n_genes is None:
                inferred_n_genes = len(vector)
            parsed[pert] = vector

        assert inferred_n_genes is not None
        return cls(
            gene_axis_digest=actual_digest,
            n_genes=inferred_n_genes,
            perturbation_ids=expected_perts,
            profiles=MappingProxyType(parsed),
        )

    def to_matrix(self) -> np.ndarray:
        """Return a ``(n_perts, n_genes)`` float64 array in canonical order."""
        return np.asarray(
            [self.profiles[pert] for pert in self.perturbation_ids],
            dtype=np.float64,
        )

    def to_wire(self) -> dict[str, object]:
        """Serialize in canonical perturbation order for sandbox transport."""
        return {
            "gene_axis_digest": self.gene_axis_digest,
            "profiles": {pert: list(self.profiles[pert]) for pert in self.perturbation_ids},
        }

    @classmethod
    def from_wire(
        cls,
        payload: object,
        evaluation_index: Iterable[str],
        *,
        expected_gene_axis_digest: str,
        expected_n_genes: int | None = None,
    ) -> ProfileSubmission:
        """Validate a wire-serialized profile submission."""
        if not isinstance(payload, Mapping) or set(payload) != {"gene_axis_digest", "profiles"}:
            raise ValueError("profile submission wire payload requires gene_axis_digest and profiles")
        raw_digest = payload["gene_axis_digest"]
        raw_profiles = payload["profiles"]
        if not isinstance(raw_digest, str):
            raise TypeError("profile submission gene_axis_digest must be a string")
        if not isinstance(raw_profiles, Mapping):
            raise TypeError("profile submission profiles must be a mapping")
        return cls.validate(
            raw_profiles,
            evaluation_index,
            gene_axis_digest=raw_digest,
            expected_gene_axis_digest=expected_gene_axis_digest,
            expected_n_genes=expected_n_genes,
        )

    @classmethod
    def matrix_from_wire(
        cls,
        payload: object,
        evaluation_index: Iterable[str],
        *,
        expected_gene_axis_digest: str,
        expected_n_genes: int,
    ) -> np.ndarray:
        """Validate a wire payload directly into a dense ``(n_perts, n_genes)`` array.

        Avoids retaining intermediate per-perturbation Python float tuples when
        evaluating large multi-submission batches inside the container memory cap.
        """
        if not isinstance(payload, Mapping) or set(payload) != {"gene_axis_digest", "profiles"}:
            raise ValueError("profile submission wire payload requires gene_axis_digest and profiles")
        raw_digest = payload["gene_axis_digest"]
        raw_profiles = payload["profiles"]
        if not isinstance(raw_digest, str):
            raise TypeError("profile submission gene_axis_digest must be a string")
        if not isinstance(raw_profiles, Mapping):
            raise TypeError("profile submission profiles must be a mapping")
        if isinstance(expected_n_genes, bool) or not isinstance(expected_n_genes, int) or expected_n_genes <= 0:
            raise ValueError("expected_n_genes must be a positive integer")

        expected_perts = tuple(evaluation_index)
        if not expected_perts or len(set(expected_perts)) != len(expected_perts):
            raise ValueError("evaluation_index must be non-empty and unique")
        actual_digest = normalize_sha256_digest(raw_digest, field_name="gene_axis_digest")
        expected_digest = normalize_sha256_digest(
            expected_gene_axis_digest,
            field_name="expected_gene_axis_digest",
        )
        if actual_digest != expected_digest:
            raise ValueError("submission gene_axis_digest does not match frozen gene axis")
        if any(not isinstance(key, str) or not key.strip() for key in raw_profiles):
            raise ValueError("prediction perturbation IDs must be non-empty strings")

        expected_set = set(expected_perts)
        actual_set = set(raw_profiles)
        if actual_set != expected_set:
            missing = len(expected_set - actual_set)
            extra = len(actual_set - expected_set)
            raise ValueError(
                "profile predictions do not exactly cover evaluation index "
                f"(missing={missing}, extra={extra})"
            )

        matrix = np.empty((len(expected_perts), expected_n_genes), dtype=np.float64)
        for row_idx, pert in enumerate(expected_perts):
            raw_vec = raw_profiles[pert]
            if not isinstance(raw_vec, list) or len(raw_vec) != expected_n_genes:
                vec_tuple = _validate_profile_vector(raw_vec, expected_len=expected_n_genes)
                matrix[row_idx] = vec_tuple
            else:
                if any(
                    isinstance(x, bool) or not isinstance(x, (int, float, np.integer, np.floating))
                    for x in raw_vec
                ):
                    raise TypeError("predicted profile entries must be real numbers")
                try:
                    matrix[row_idx] = raw_vec
                except OverflowError:
                    raise ValueError(
                        "predicted profile vector contains non-finite values"
                    ) from None
        if not np.all(np.isfinite(matrix)):
            raise ValueError("predicted profile vector contains non-finite values")
        return matrix


def _validate_profile_vector(
    raw: object,
    *,
    expected_len: int | None = None,
) -> tuple[float, ...]:
    if isinstance(raw, (str, bytes, Mapping)):
        raise TypeError("predicted profile vector must be a 1-D sequence of finite numbers")
    if isinstance(raw, np.ndarray):
        if raw.ndim != 1:
            raise ValueError("predicted profile vector must be 1-D")
        if raw.dtype == np.bool_ or not (
            np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.floating)
        ):
            raise TypeError("predicted profile vector must contain real numbers")
        if raw.size == 0:
            raise ValueError("predicted profile vector must not be empty")
        if expected_len is not None and raw.shape[0] != expected_len:
            raise ValueError(
                f"predicted profile vector length ({raw.shape[0]}) "
                f"does not match gene axis length ({expected_len})"
            )
        arr = raw.astype(np.float64, copy=False)
        if not np.all(np.isfinite(arr)):
            raise ValueError("predicted profile vector contains non-finite values")
        return tuple(float(x) for x in arr.tolist())

    if not isinstance(raw, Iterable):
        raise TypeError("predicted profile vector must be a 1-D sequence of finite numbers")

    if isinstance(raw, (Sequence, Sized)):
        size = len(raw)
        if size == 0:
            raise ValueError("predicted profile vector must not be empty")
        if expected_len is not None and size != expected_len:
            raise ValueError(
                f"predicted profile vector length ({size}) "
                f"does not match gene axis length ({expected_len})"
            )

    values: list[float] = []
    for item in raw:
        if expected_len is not None and len(values) == expected_len:
            raise ValueError(
                f"predicted profile vector length exceeds gene axis length ({expected_len})"
            )
        if isinstance(item, bool) or not isinstance(item, (int, float, np.integer, np.floating)):
            raise TypeError("predicted profile entries must be real numbers")
        val = float(item)
        if not math.isfinite(val):
            raise ValueError("predicted profile vector contains non-finite values")
        values.append(val)
    if not values:
        raise ValueError("predicted profile vector must not be empty")
    if expected_len is not None and len(values) != expected_len:
        raise ValueError(
            f"predicted profile vector length ({len(values)}) "
            f"does not match gene axis length ({expected_len})"
        )
    return tuple(values)


__all__ = [
    "ProfileSubmission",
    "compute_gene_axis_digest",
    "normalize_sha256_digest",
]
