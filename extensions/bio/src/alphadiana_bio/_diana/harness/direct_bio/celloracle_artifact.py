"""A constructed fixture for ridge GRN fitting and mean knockout propagation."""

from __future__ import annotations

import hashlib
import io
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from alphadiana.benchmarks.bio.content import ContentReference
from alphadiana.benchmarks.bio.score_artifact import (
    BioPublicTask,
    BoundFile,
    CandidateScore,
    CandidateScores,
    CellOracleMethod,
    Digest,
    Finite,
    Name,
    Strict,
    canonical_digest,
)


class CellOracleBaseGRN(Strict):
    schema_version: Literal[1] = 1
    source_revision: Name
    regulators_by_target: dict[Name, tuple[Name, ...]] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_edges(self):
        for target, regulators in self.regulators_by_target.items():
            if not regulators:
                raise ValueError("CellOracle Base GRN target must have regulators")
            if len(set(regulators)) != len(regulators):
                raise ValueError("CellOracle Base GRN regulators must be unique")
            if target in regulators:
                raise ValueError(
                    "CellOracle Base GRN cannot contain self-regulating edges"
                )
        return self


class CellOracleControlMatrix(Strict):
    schema_version: Literal[1] = 1
    cell_context: Name
    control_label: Name
    feature_ids: tuple[Name, ...] = Field(min_length=2)
    cells: tuple[tuple[Finite, ...], ...] = Field(min_length=2)

    @model_validator(mode="after")
    def valid_matrix(self):
        if len(set(self.feature_ids)) != len(self.feature_ids):
            raise ValueError("CellOracle control feature_ids must be unique")
        width = len(self.feature_ids)
        if any(len(row) != width for row in self.cells):
            raise ValueError(
                "CellOracle control rows must match the feature_ids length"
            )
        return self


class CellOracleTargetMapping(Strict):
    coefficients: tuple[Finite, ...] = Field(min_length=2)
    intercept: Finite


class CellOracleReadout(Strict):
    schema_version: Literal[1] = 1
    unit_id: Name
    task_package_digest: Digest
    split_digest: Digest
    feature_ids: tuple[Name, ...] = Field(min_length=2)
    train_candidate_ids: tuple[Name, ...] = Field(min_length=1)
    fit_inputs_digest: Digest
    readout_alpha: Finite = Field(gt=0)
    refit: Literal[False] = False
    mappings: dict[Name, CellOracleTargetMapping] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_readout(self):
        if len(set(self.feature_ids)) != len(self.feature_ids):
            raise ValueError("CellOracle readout feature_ids must be unique")
        if len(set(self.train_candidate_ids)) != len(self.train_candidate_ids):
            raise ValueError("CellOracle readout train_candidate_ids must be unique")
        width = len(self.feature_ids)
        if any(len(m.coefficients) != width for m in self.mappings.values()):
            raise ValueError(
                "CellOracle readout coefficients must match the feature_ids length"
            )
        return self


class CellOracleTaskSpec(Strict):
    schema_version: Literal[1] = 1
    unit_id: Name
    task_package_digest: Digest
    split_digest: Digest
    cell_context: Name
    source_revision: Name
    feature_ids: tuple[Name, ...] = Field(min_length=2)
    control_label: Name
    ridge_alpha: Finite = Field(default=10.0, gt=0)
    propagation_steps: int = Field(default=3, ge=1, le=20)
    base_grn: BoundFile
    control: BoundFile
    readout: BoundFile

    @model_validator(mode="after")
    def unique_features(self):
        if len(set(self.feature_ids)) != len(self.feature_ids):
            raise ValueError("CellOracle specification feature_ids must be unique")
        return self


def _approved_file(
    root: Path, binding: BoundFile, *, format: Literal["json", "npz"] = "json"
) -> bytes:
    if binding.reference_path is None:
        raise ValueError("CellOracle inputs require an independent approved reference")
    if any(
        Path(path).is_absolute() or not (root / path).resolve().is_relative_to(root)
        for path in (binding.path, binding.reference_path)
    ):
        raise ValueError("CellOracle artifact reference escapes its specification root")
    return ContentReference(
        path=binding.path, reference_path=binding.reference_path, format=format
    ).read(root, max_bytes=32 * 1024**2)


def _load_control_array(
    payload: bytes,
    *,
    path: str,
    expected_context: str,
    expected_label: str,
    expected_features: tuple[str, ...],
) -> Any:
    import numpy as np

    if path.endswith(".npz"):
        try:
            with np.load(io.BytesIO(payload), allow_pickle=False) as archive:
                if set(archive.files) != {
                    "cell_context",
                    "control_label",
                    "feature_ids",
                    "cells",
                }:
                    raise ValueError("invalid CellOracle control NPZ keys")
                cell_context = str(archive["cell_context"].item())
                control_label = str(archive["control_label"].item())
                feature_ids = tuple(str(x) for x in archive["feature_ids"].tolist())
                cells = np.asarray(archive["cells"], dtype=float)
        except Exception as exc:
            if isinstance(exc, ValueError):
                raise
            raise ValueError("invalid CellOracle control NPZ archive") from None
    else:
        try:
            matrix = CellOracleControlMatrix.model_validate_json(payload)
        except ValidationError:
            raise ValueError("invalid CellOracle control matrix JSON") from None
        cell_context = matrix.cell_context
        control_label = matrix.control_label
        feature_ids = matrix.feature_ids
        cells = np.asarray(matrix.cells, dtype=float)

    if (
        cell_context != expected_context
        or control_label != expected_label
        or feature_ids != expected_features
    ):
        raise ValueError(
            "CellOracle control metadata or feature axis does not match specification"
        )
    if (
        cells.ndim != 2
        or cells.shape[0] < 2
        or cells.shape[1] != len(expected_features)
        or not np.isfinite(cells).all()
    ):
        raise ValueError("CellOracle control cells must be a finite 2D matrix")
    return cells


def fit_celloracle_grn(
    control_cells: Any,
    feature_ids: Sequence[str],
    regulators_by_target: Mapping[str, Sequence[str]],
    *,
    ridge_alpha: float = 10.0,
) -> tuple[Any, frozenset[str]]:
    """Fit the context-specific CellOracle linear GRN via per-target Ridge regression."""
    import numpy as np

    features = tuple(feature_ids)
    if len(features) < 2 or len(set(features)) != len(features):
        raise ValueError("feature_ids must contain at least two unique gene IDs")
    if (
        isinstance(ridge_alpha, bool)
        or not isinstance(ridge_alpha, (int, float))
        or not np.isfinite(ridge_alpha)
        or float(ridge_alpha) <= 0.0
    ):
        raise ValueError("ridge_alpha must be a positive finite number")
    cells = np.asarray(control_cells, dtype=float)
    if (
        cells.ndim != 2
        or cells.shape[0] < 2
        or cells.shape[1] != len(features)
        or not np.isfinite(cells).all()
    ):
        raise ValueError("control_cells must be a finite 2D array matching feature_ids")

    index_by_gene = {gene: idx for idx, gene in enumerate(features)}
    centered = cells - cells.mean(axis=0, keepdims=True)
    size = len(features)
    coef_matrix = np.zeros((size, size), dtype=float)
    active_regulators: set[str] = set()
    alpha = float(ridge_alpha)

    for target, raw_regulators in regulators_by_target.items():
        regulators = tuple(raw_regulators)
        if len(set(regulators)) != len(regulators) or target in regulators:
            raise ValueError(
                "regulators_by_target must contain unique non-self regulator IDs"
            )
        target_idx = index_by_gene.get(target)
        if target_idx is None:
            continue
        reg_indices = [index_by_gene[reg] for reg in regulators if reg in index_by_gene]
        if not reg_indices:
            continue
        for reg in regulators:
            if reg in index_by_gene:
                active_regulators.add(reg)
        x_reg = centered[:, reg_indices]
        y_target = centered[:, target_idx]
        gram = x_reg.T @ x_reg + alpha * np.eye(len(reg_indices), dtype=float)
        rhs = x_reg.T @ y_target
        weights = np.linalg.solve(gram, rhs)
        coef_matrix[reg_indices, target_idx] = weights

    if not active_regulators:
        raise ValueError("CellOracle Base GRN has no active edges on feature_ids")
    if not np.isfinite(coef_matrix).all() or np.any(np.diag(coef_matrix) != 0.0):
        raise ValueError("fitted CellOracle GRN coefficient matrix is invalid")
    return coef_matrix, frozenset(active_regulators)


def simulate_celloracle_shifts(
    control_mean: Any,
    coef_matrix: Any,
    feature_ids: Sequence[str],
    perturbation_ids: Sequence[str],
    *,
    propagation_steps: int = 3,
) -> Any:
    """Propagate in-silico TF knockout perturbations through the fitted GRN."""
    import numpy as np

    if (
        isinstance(propagation_steps, bool)
        or not isinstance(propagation_steps, int)
        or not 1 <= propagation_steps <= 20
    ):
        raise ValueError("propagation_steps must be an integer in [1, 20]")
    features = tuple(feature_ids)
    mean = np.asarray(control_mean, dtype=float)
    matrix = np.asarray(coef_matrix, dtype=float)
    size = len(features)
    if (
        mean.shape != (size,)
        or matrix.shape != (size, size)
        or not np.isfinite(mean).all()
        or not np.isfinite(matrix).all()
        or np.any(np.diag(matrix) != 0.0)
    ):
        raise ValueError("invalid CellOracle control_mean or coef_matrix")

    index_by_gene = {gene: idx for idx, gene in enumerate(features)}
    shifts = np.zeros((len(perturbation_ids), size), dtype=float)
    for row_idx, pert in enumerate(perturbation_ids):
        gene_idx = index_by_gene.get(pert)
        if gene_idx is None:
            raise ValueError(
                f"supported CellOracle perturbation {pert!r} is absent from feature_ids"
            )
        delta_knockout = -float(mean[gene_idx])
        delta = np.zeros(size, dtype=float)
        delta[gene_idx] = delta_knockout
        for _ in range(propagation_steps):
            delta = delta @ matrix
            delta[gene_idx] = delta_knockout
        shifts[row_idx] = delta

    if not np.isfinite(shifts).all():
        raise ValueError("simulated CellOracle expression shifts must be finite")
    return shifts


def _fit_inputs_digest(
    public: BioPublicTask,
    feature_ids: Sequence[str],
    control_cells: Any,
    regulators_by_target: Mapping[str, Sequence[str]],
    *,
    ridge_alpha: float,
    propagation_steps: int,
    readout_alpha: float,
) -> str:
    import numpy as np

    # Hash decoded values so the same matrix can be stored in JSON or NPZ.
    cells = np.ascontiguousarray(control_cells, dtype="<f8")
    return canonical_digest(
        {
            "unit_id": public.unit_id,
            "task_package_digest": public.task_package_digest,
            "split_digest": public.split_digest,
            "feature_ids": list(feature_ids),
            "train_ids": list(public.train_ids),
            "target_ids": list(public.target_ids),
            "train_examples": [
                r.model_dump(mode="json") for r in public.train_examples
            ],
            "control_shape": cells.shape,
            "control_values": hashlib.sha256(memoryview(cells)).hexdigest(),
            "regulators_by_target": dict(regulators_by_target),
            "ridge_alpha": float(ridge_alpha),
            "propagation_steps": propagation_steps,
            "readout_alpha": float(readout_alpha),
        }
    )


def fit_celloracle_readout(
    public: BioPublicTask,
    *,
    feature_ids: Sequence[str],
    control_cells: Any,
    regulators_by_target: Mapping[str, Sequence[str]],
    ridge_alpha: float = 10.0,
    propagation_steps: int = 3,
    readout_alpha: float = 1.0,
) -> CellOracleReadout:
    """Fit a strictly TRAIN-only linear readout from simulated TF knockout shifts."""
    import numpy as np

    if (
        isinstance(readout_alpha, bool)
        or not isinstance(readout_alpha, (int, float))
        or not np.isfinite(readout_alpha)
        or float(readout_alpha) <= 0.0
    ):
        raise ValueError("readout_alpha must be a positive finite number")
    features = tuple(feature_ids)
    cells = np.asarray(control_cells, dtype=float)
    coef_matrix, active_regulators = fit_celloracle_grn(
        cells,
        features,
        regulators_by_target,
        ridge_alpha=ridge_alpha,
    )
    train_tfs = tuple(g for g in public.train_ids if g in active_regulators)
    if not train_tfs:
        raise ValueError(
            "CellOracle readout fitting requires at least one training TF in the Base GRN"
        )
    control_mean = cells.mean(axis=0)
    train_shifts = simulate_celloracle_shifts(
        control_mean,
        coef_matrix,
        features,
        train_tfs,
        propagation_steps=propagation_steps,
    )
    size = len(features)
    gram = train_shifts.T @ train_shifts + float(readout_alpha) * np.eye(
        size, dtype=float
    )
    by_pair = {(r.pert, r.pheno): r.mean_diff for r in public.train_examples}
    mappings: dict[str, CellOracleTargetMapping] = {}
    for target in public.target_ids:
        all_target_values = [
            r.mean_diff for r in public.train_examples if r.pheno == target
        ]
        intercept = float(sum(all_target_values) / len(all_target_values))
        if any((tf, target) not in by_pair for tf in train_tfs):
            raise ValueError(
                "public TRAIN examples must cover every training TF and target"
            )
        y = np.asarray(
            [by_pair[(tf, target)] - intercept for tf in train_tfs], dtype=float
        )
        coefficients = np.linalg.solve(gram, train_shifts.T @ y)
        mappings[target] = CellOracleTargetMapping(
            coefficients=tuple(float(v) for v in coefficients.tolist()),
            intercept=intercept,
        )
    return CellOracleReadout(
        unit_id=public.unit_id,
        task_package_digest=public.task_package_digest,
        split_digest=public.split_digest,
        feature_ids=features,
        train_candidate_ids=train_tfs,
        readout_alpha=float(readout_alpha),
        fit_inputs_digest=_fit_inputs_digest(
            public,
            features,
            cells,
            regulators_by_target,
            ridge_alpha=ridge_alpha,
            propagation_steps=propagation_steps,
            readout_alpha=readout_alpha,
        ),
        refit=False,
        mappings=mappings,
    )


def celloracle_scores(
    public: BioPublicTask, binding: BoundFile, base: Path
) -> CandidateScores:
    """Run the hash-bound mean-propagation approximation for a constructed fixture."""
    from alphadiana.data_preprocess.bio.target_scoring import score_arrays

    if public.unsupported_candidate_ids:
        raise ValueError(
            "CellOracle cannot score a task with unsupported candidates on its frozen axis"
        )

    root = (base / binding.path).resolve().parent
    try:
        spec = CellOracleTaskSpec.model_validate_json(binding.read(base))
    except ValidationError:
        raise ValueError("invalid CellOracle task specification") from None

    if (
        spec.unit_id != public.unit_id
        or spec.task_package_digest != public.task_package_digest
        or spec.split_digest != public.split_digest
        or spec.cell_context != public.cell_context
    ):
        raise ValueError(
            "CellOracle specification identities do not match the selected Bio task"
        )

    try:
        base_grn = CellOracleBaseGRN.model_validate_json(
            _approved_file(root, spec.base_grn)
        )
    except ValidationError:
        raise ValueError("invalid CellOracle Base GRN artifact") from None

    try:
        readout = CellOracleReadout.model_validate_json(
            _approved_file(root, spec.readout)
        )
    except ValidationError:
        raise ValueError("invalid CellOracle readout artifact") from None

    if (
        readout.unit_id != public.unit_id
        or readout.task_package_digest != public.task_package_digest
        or readout.split_digest != public.split_digest
        or readout.feature_ids != spec.feature_ids
        or not set(readout.train_candidate_ids) <= set(public.train_ids)
        or set(readout.train_candidate_ids) & set(public.candidate_ids)
        or set(readout.mappings) != set(public.target_ids)
    ):
        raise ValueError(
            "CellOracle readout identities or populations do not match the selected Bio task"
        )

    control_cells = _load_control_array(
        _approved_file(
            root,
            spec.control,
            format="npz" if spec.control.path.endswith(".npz") else "json",
        ),
        path=spec.control.path,
        expected_context=spec.cell_context,
        expected_label=spec.control_label,
        expected_features=spec.feature_ids,
    )

    if readout.fit_inputs_digest != _fit_inputs_digest(
        public,
        spec.feature_ids,
        control_cells,
        base_grn.regulators_by_target,
        ridge_alpha=spec.ridge_alpha,
        propagation_steps=spec.propagation_steps,
        readout_alpha=readout.readout_alpha,
    ):
        raise ValueError(
            "CellOracle readout fit inputs do not match the task specification"
        )

    coef_matrix, active_regulators = fit_celloracle_grn(
        control_cells,
        spec.feature_ids,
        base_grn.regulators_by_target,
        ridge_alpha=spec.ridge_alpha,
    )
    expected_train_tfs = tuple(g for g in public.train_ids if g in active_regulators)
    if readout.train_candidate_ids != expected_train_tfs:
        raise ValueError(
            "CellOracle readout train_candidate_ids do not match the active training TFs"
        )
    if not set(public.candidate_ids) <= active_regulators:
        raise ValueError("CellOracle Base GRN does not cover the frozen candidate axis")

    control_mean = control_cells.mean(axis=0)
    shifts = simulate_celloracle_shifts(
        control_mean,
        coef_matrix,
        spec.feature_ids,
        public.candidate_ids,
        propagation_steps=spec.propagation_steps,
    )
    predicted_means = control_mean + shifts
    scores_by_target = {
        target: score_arrays(
            predicted_means,
            control_mean,
            {
                "feature_ids": list(spec.feature_ids),
                "coefficients": list(readout.mappings[target].coefficients),
                "intercept": readout.mappings[target].intercept,
            },
        )
        for target in public.target_ids
    }

    result = CandidateScores(
        task_digest=public.digest,
        candidate_ids=public.candidate_ids,
        target_ids=public.target_ids,
        method=CellOracleMethod(
            source_revision=spec.source_revision,
            base_grn_sha256=spec.base_grn.sha256,
            readout_sha256=spec.readout.sha256,
            feature_axis_digest=canonical_digest(list(spec.feature_ids)),
            control_digest=spec.control.sha256,
            control_label=spec.control_label,
            control_cells=int(control_cells.shape[0]),
            ridge_alpha=spec.ridge_alpha,
            propagation_steps=spec.propagation_steps,
        ),
        scores=tuple(
            CandidateScore(
                pert=candidate,
                pheno=target,
                hit_score=float(scores_by_target[target][idx]),
            )
            for idx, candidate in enumerate(public.candidate_ids)
            for target in public.target_ids
        ),
    )
    result.submission(public)
    return result
