"""Prepare the real STATE-compatible PerturbHD gene-discovery demo inputs."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from alphacore.environments.bio.state_receipts import load_state_inference_receipt
from alphacore.environments.bio.state_model import (
    StateModelBinding,
    load_state_model_binding,
)
from alphadiana.data_preprocess.bio.perturbhd.contracts import (
    CELL_LINES,
    DATASET_IDS,
    PerturbHDSplitManifest,
    load_contract,
)
from alphadiana.data_preprocess.bio.state_mapping import (
    load_state_public_mapping,
    load_state_release_pins,
)

DATASET_ID = "replogle_k562_essential_full"
PHENOTYPE = "HALLMARK_TNFA_SIGNALING_VIA_NFKB"
SPLIT_COLUMN = "split-3"
SPLIT_NAME = "val"
CONTROL = "non-targeting"
PERTURBHD_REVISION = "36620ca45f18fb088dd894cea5336744524dff0a"
DEFAULT_STATE_MODEL_BINDING = (
    Path(__file__).resolve().parent / "state_models/state-fewshot-k562.yaml"
)


@dataclass(frozen=True, slots=True)
class GeneDiscoveryInputs:
    """Operator-owned paths needed to prepare one frozen demo task."""

    state_model_dir: Path
    perturbhd_parquet: Path | None
    run_dir: Path
    dataset_id: str = DATASET_ID
    state_model_binding: Path = DEFAULT_STATE_MODEL_BINDING
    state_cli: Path = Path("state")
    gpu: str = "0"
    cells_per_perturbation: int = 64
    split_manifest: Path | None = None

    def __post_init__(self) -> None:
        if (self.perturbhd_parquet is None) == (self.split_manifest is None):
            raise ValueError(
                "Gene Discovery requires exactly one of perturbhd_parquet or split_manifest"
            )


@dataclass(frozen=True, slots=True)
class PreparedGeneDiscovery:
    """Public STATE evidence and optional coordinator-only validation labels."""

    candidates: tuple[str, ...]
    effects: Mapping[str, float]
    labels: Mapping[str, bool] | None
    checkpoint_sha256: str
    state_image_reference: str
    state_image_digest: str
    state_output_sha256: str
    train_count: int
    calibration_r2: float
    state_output: Path
    calibration_alpha: float | None = None
    dataset_id: str = DATASET_ID


@dataclass(frozen=True, slots=True)
class PreparedGeneDiscoveryInputs:
    """Frozen task files ready for execution by a STATE provider."""

    candidates: tuple[str, ...]
    labels: Mapping[str, bool] | None
    checkpoint: Path
    checkpoint_sha256: str
    released_prediction: Path
    perturbhd_parquet: Path | None
    basal_path: Path
    candidate_tsv: Path
    state_output: Path
    dataset_id: str = DATASET_ID
    split_manifest_digest: str | None = None
    gene_axis: tuple[str, ...] = ()
    released_prediction_sha256: str | None = None


def validate_gene_discovery_binding(
    binding: StateModelBinding,
    dataset_id: str,
) -> None:
    """Reject a STATE model whose cell context differs from the dataset."""

    if dataset_id not in DATASET_IDS:
        raise ValueError(f"unsupported PerturbHD dataset_id: {dataset_id!r}")
    dataset_context = CELL_LINES[dataset_id].casefold()
    model_context = binding.model_spec.cell_context.casefold()
    if model_context != dataset_context:
        raise ValueError(
            "STATE model context does not match PerturbHD dataset: "
            f"model={binding.model_spec.cell_context!r}, dataset={dataset_id!r}"
        )


def validate_gene_discovery_dataset(dataset_id: str, parquet: Path) -> None:
    """Bind a PerturbHD dataset identity to its canonical analysis file."""

    if dataset_id not in DATASET_IDS:
        raise ValueError(f"unsupported PerturbHD dataset_id: {dataset_id!r}")
    expected = f"{dataset_id}-h.all-all.pq"
    if parquet.name != expected:
        raise ValueError(
            "PerturbHD parquet does not match dataset_id: "
            f"expected {expected!r}, got {parquet.name!r}"
        )


def load_gene_discovery_candidate_split(
    path: Path, dataset_id: str, binding: StateModelBinding
) -> tuple[tuple[str, ...], str]:
    """Load outcome-free validation candidates supported by the bound STATE model."""
    validate_gene_discovery_binding(binding, dataset_id)
    manifest = load_contract(path, PerturbHDSplitManifest)
    if manifest.dataset_id != dataset_id or manifest.seed != int(SPLIT_COLUMN.rsplit("-", 1)[1]):
        raise ValueError(f"Gene Discovery requires a {dataset_id} {SPLIT_COLUMN} manifest")
    if manifest.evidence_source not in {"official", "artifact-derived"}:
        raise ValueError("Gene Discovery requires official or artifact-derived split membership")
    supported = set(load_state_public_mapping(binding.model_spec).perturbation_axis) - {CONTROL}
    candidates = tuple(
        member.perturbation
        for member in manifest.members
        if member.split == SPLIT_NAME and member.perturbation in supported
    )
    if len(candidates) < 2:
        raise ValueError("STATE and the split manifest do not share enough validation candidates")
    return candidates, manifest.digest


def prepare_gene_discovery_inputs(
    paths: GeneDiscoveryInputs,
    *,
    reuse_state_output: bool = True,
    require_released_prediction: bool = True,
) -> PreparedGeneDiscoveryInputs:
    """Normalize benchmark/model inputs without starting STATE inference.

    A split manifest supplies candidates without outcomes and skips calibration inputs.
    With a benchmark Parquet, set ``require_released_prediction=False`` to skip calibration.
    The returned prediction path still points to the release location.
    """

    import anndata as ad
    import numpy as np
    import pandas as pd

    model_dir = paths.state_model_dir.resolve()
    binding = load_state_model_binding(paths.state_model_binding)
    parquet = paths.perturbhd_parquet
    checkpoint = model_dir / "checkpoints" / "best.ckpt"
    released_prediction = model_dir / "eval_best.ckpt" / "adata_pred.h5ad"
    released_real = model_dir / "eval_best.ckpt" / "adata_real.h5ad"
    required_inputs = [checkpoint]
    if require_released_prediction and parquet is not None:
        required_inputs.append(released_prediction)
    required_inputs.append(released_real)
    if parquet is not None:
        validate_gene_discovery_binding(binding, paths.dataset_id)
        validate_gene_discovery_dataset(paths.dataset_id, parquet)
        required_inputs.append(parquet)
    for required in required_inputs:
        if not Path(required).is_file():
            raise FileNotFoundError(f"required demo input is missing: {required}")
    if paths.cells_per_perturbation < 1:
        raise ValueError("cells_per_perturbation must be positive")

    release = load_state_release_pins(binding.model_spec)
    checkpoint_sha256 = _sha256(checkpoint)
    if checkpoint_sha256 != binding.checkpoint_sha256:
        raise ValueError(
            "selected STATE checkpoint does not match state_model_binding: "
            f"expected {binding.checkpoint_sha256}, got {checkpoint_sha256}"
        )
    # Basal controls always come from adata_real; calibration reads adata_pred.
    _require_release_file(released_real, release.adata_real_sha256)
    released_prediction_sha256 = None
    if released_prediction in required_inputs:
        _require_release_file(released_prediction, release.adata_pred_sha256)
        released_prediction_sha256 = release.adata_pred_sha256
    mapping = load_state_public_mapping(binding.model_spec)
    split_manifest_digest = None
    if paths.split_manifest is not None:
        candidates, split_manifest_digest = load_gene_discovery_candidate_split(
            paths.split_manifest, paths.dataset_id, binding
        )
        labels = None
    else:
        assert parquet is not None  # GeneDiscoveryInputs requires one candidate source.
        supported = set(mapping.perturbation_axis) - {CONTROL}
        candidates, labels = _benchmark_candidates_and_labels(parquet, supported)

    paths.run_dir.mkdir(parents=True, exist_ok=True)
    private = paths.run_dir / "private-preparation"
    private.mkdir(parents=True, exist_ok=True)
    private.chmod(0o700)
    basal_path = private / "basal.h5ad"
    candidate_tsv = private / "candidates.tsv"
    state_output = private / "state-predicted.h5ad"
    if not reuse_state_output or not state_output.is_file():
        real = ad.read_h5ad(released_real, backed="r")
        control_rows = np.flatnonzero(real.obs["gene"].astype(str).to_numpy() == CONTROL)
        if len(control_rows) < paths.cells_per_perturbation:
            raise ValueError("released data has too few basal control cells")
        basal = real[control_rows[: paths.cells_per_perturbation]].to_memory()
        _write_state_basal(basal, basal_path)
        pd.DataFrame(
            {
                "perturbation": candidates,
                "num_cells": [paths.cells_per_perturbation] * len(candidates),
            }
        ).to_csv(candidate_tsv, sep="\t", index=False)
    return PreparedGeneDiscoveryInputs(
        candidates=candidates,
        labels=labels,
        checkpoint=checkpoint,
        checkpoint_sha256=checkpoint_sha256,
        released_prediction=released_prediction,
        perturbhd_parquet=paths.perturbhd_parquet,
        basal_path=basal_path,
        candidate_tsv=candidate_tsv,
        state_output=state_output,
        dataset_id=paths.dataset_id,
        split_manifest_digest=split_manifest_digest,
        gene_axis=tuple(mapping.gene_axis),
        released_prediction_sha256=released_prediction_sha256,
    )


def _require_release_file(path: Path, expected_sha256: str) -> None:
    actual = _sha256(path)
    if actual != expected_sha256:
        raise ValueError(
            f"STATE release file {path.name} does not match its reviewed pin: "
            f"expected {expected_sha256}, got {actual}"
        )


def _write_state_basal(basal: Any, path: Path) -> None:
    """Write legacy H5AD strings for STATE readers while preserving missing metadata."""
    import pandas as pd

    for frame in (basal.obs, basal.var):
        if isinstance(frame.index.dtype, pd.StringDtype):
            frame.index = frame.index.astype(object)
        for column, values in frame.items():
            if isinstance(values.dtype, pd.StringDtype):
                values = values.astype("category")
            elif not (
                isinstance(values.dtype, pd.CategoricalDtype)
                and isinstance(values.cat.categories.dtype, pd.StringDtype)
            ):
                continue
            frame[column] = values.cat.rename_categories(values.cat.categories.astype(object))
    basal.write_h5ad(path)


def _benchmark_candidates_and_labels(
    parquet: Path, supported: set[str]
) -> tuple[tuple[str, ...], dict[str, bool]]:
    import pandas as pd

    benchmark = pd.read_parquet(parquet)
    required_columns = {"pert", "pheno", "mean_diff", SPLIT_COLUMN}
    missing_columns = sorted(required_columns - set(benchmark.columns))
    if missing_columns:
        raise ValueError(f"PerturbHD parquet is missing columns: {missing_columns}")
    task_rows = benchmark[benchmark["pheno"] == PHENOTYPE].copy()
    if task_rows.empty:
        raise ValueError(f"PerturbHD parquet does not contain phenotype {PHENOTYPE!r}")

    full_validation = task_rows[task_rows[SPLIT_COLUMN] == SPLIT_NAME]
    candidates = tuple(sorted(set(full_validation["pert"].astype(str)) & supported))
    if len(candidates) < 2:
        raise ValueError("STATE and PerturbHD do not share enough validation candidates")

    hit_count = max(1, math.floor(0.02 * len(full_validation)))
    hit_threshold = float(full_validation["mean_diff"].nlargest(hit_count).iloc[-1])
    full_hits = set(full_validation.loc[full_validation["mean_diff"] >= hit_threshold, "pert"])
    if not full_hits.issubset(candidates):
        raise ValueError("chosen compatibility slice drops an official validation hit")
    return candidates, {gene: gene in full_hits for gene in candidates}


def load_gene_discovery_evidence(
    prepared: PreparedGeneDiscoveryInputs,
) -> PreparedGeneDiscovery:
    """Calibrate one completed STATE output against the public training split."""

    import anndata as ad
    import numpy as np
    import pandas as pd

    from .target_scoring import fit_train_mapping, require_training_axis

    if prepared.perturbhd_parquet is None or prepared.labels is None:
        raise ValueError("calibration and grading require the PerturbHD benchmark Parquet")
    if prepared.released_prediction_sha256 is None or not prepared.gene_axis:
        raise ValueError(
            "calibration requires a pinned released prediction and the bound gene axis"
        )
    # Re-read the bytes calibration will use; the earlier check may be stale.
    _require_release_file(prepared.released_prediction, prepared.released_prediction_sha256)
    if not prepared.state_output.is_file():
        raise FileNotFoundError(f"STATE output is missing: {prepared.state_output}")
    state_receipt = load_state_inference_receipt(
        prepared.state_output,
        expected_checkpoint_sha256=prepared.checkpoint_sha256,
        expected_seed=42,
    )
    benchmark = pd.read_parquet(prepared.perturbhd_parquet)
    candidates = prepared.candidates
    calibration, train_ids, train_r2 = fit_train_mapping(
        prepared.released_prediction,
        benchmark,
        phenotype=PHENOTYPE,
        split_column=SPLIT_COLUMN,
        control=CONTROL,
        alphas=np.logspace(-2, 5, 16),
    )
    ridge = calibration.steps[-1][1]
    # Releases may name columns positionally; live STATE output carries gene names.
    require_training_axis(calibration.feature_names_in_, prepared.gene_axis)

    live = ad.read_h5ad(prepared.state_output, backed="r")
    try:
        if live.var_names.tolist() != list(prepared.gene_axis):
            raise ValueError("prediction gene axis does not match the bound STATE gene axis")
        live_labels = live.obs["gene"].astype(str).to_numpy()
        live_means = _mean_by_label(live, live_labels)
    finally:
        live.file.close()
    live_control = live_means[CONTROL]
    live_x = np.stack([live_means[gene] - live_control for gene in candidates])
    predicted = calibration.predict(pd.DataFrame(live_x, columns=calibration.feature_names_in_))
    effects = {gene: float(value) for gene, value in zip(candidates, predicted, strict=True)}
    return PreparedGeneDiscovery(
        candidates=candidates,
        effects=effects,
        labels=prepared.labels,
        checkpoint_sha256=prepared.checkpoint_sha256,
        state_image_reference=state_receipt.image_reference,
        state_image_digest=state_receipt.image_digest,
        state_output_sha256=state_receipt.output_sha256,
        train_count=len(train_ids),
        calibration_r2=train_r2,
        state_output=prepared.state_output,
        calibration_alpha=float(ridge.alpha_),
        dataset_id=prepared.dataset_id,
    )


def _mean_by_label(adata: Any, labels: Any) -> dict[str, Any]:
    from .target_scoring import mean_by_label

    return mean_by_label(adata, labels)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


__all__ = [
    "CONTROL",
    "DATASET_ID",
    "DEFAULT_STATE_MODEL_BINDING",
    "GeneDiscoveryInputs",
    "PERTURBHD_REVISION",
    "PHENOTYPE",
    "PreparedGeneDiscovery",
    "PreparedGeneDiscoveryInputs",
    "load_gene_discovery_evidence",
    "load_gene_discovery_candidate_split",
    "prepare_gene_discovery_inputs",
    "validate_gene_discovery_binding",
    "validate_gene_discovery_dataset",
]
