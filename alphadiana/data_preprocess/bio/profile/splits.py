"""Fixed-seed single-gene split generation and task package construction.

Split mechanics reproduce ``cell-gears==0.1.2``
(``gears/data_utils.py::DataSplitter.get_simulation_split_single``) so that
Norman (``seed=42``) and the 4 Replogle/Nadig cell lines share one reproducible
single-gene split protocol with fixed-seed receipts.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

import numpy as np

from alphadiana.scorer.bio.profile_models import compute_gene_axis_digest

from .contracts import (
    CONTROL_TOKENS,
    PROFILE_CELL_LINES,
    PROFILE_DATASET_IDS,
    PROFILE_DEFAULT_SEEDS,
    DESelectionMethod,
    DESStatus,
    ProfileSourceRegistry,
    ProfileSourceVerification,
    ProfileSplitGenerationReceipt,
    ProfileSplitGenerationUnit,
    ProfileSplitManifest,
    ProfileSplitMember,
    ProfileTaskPackage,
    classify_perturbation,
    extract_single_gene,
    load_profile_source_registry,
    profile_evaluator_contract_digest,
    profile_unit_id,
    verify_profile_dataset_source,
)


def _gears_simulation_split_single_step(
    pert_list: Sequence[str],
    train_gene_set_size: float,
    seed: int,
) -> tuple[list[str], list[str]]:
    """Reproduce ``cell-gears==0.1.2`` ``DataSplitter.get_simulation_split_single``."""
    unique_genes = np.unique([extract_single_gene(pert) for pert in pert_list])
    n_train = int(len(unique_genes) * train_gene_set_size)
    if n_train < 1 or n_train >= len(unique_genes):
        raise ValueError(
            f"cannot split {len(unique_genes)} unique perturbation genes with "
            f"train_gene_set_size={train_gene_set_size}"
        )
    # Match cell-gears 0.1.2's legacy MT19937 RandomState(seed) sampling exactly
    # without mutating process-global numpy RNG state.
    rng = np.random.RandomState(seed)
    train_genes = set(rng.choice(unique_genes, n_train, replace=False).tolist())
    ood_genes = set(np.setdiff1d(unique_genes, list(train_genes)).tolist())
    pert_train = [p for p in pert_list if extract_single_gene(p) in train_genes]
    pert_test = [p for p in pert_list if extract_single_gene(p) in ood_genes]
    if len(pert_train) + len(pert_test) != len(pert_list):
        raise AssertionError("split partition failed to cover all single-gene perturbations")
    return pert_train, pert_test


def generate_single_gene_split(
    *,
    dataset_id: str,
    conditions: Iterable[str],
    seed: int | None = None,
    train_gene_set_size: float = 0.75,
    val_train_fraction: float = 0.90,
    source_verification: ProfileSourceVerification | None = None,
) -> ProfileSplitManifest:
    """Generate a deterministic single-gene train/val/test split manifest.

    Double perturbations (such as Norman combinatorial pairs) are retained in
    ``combinatorial_perturbations`` for a later combinatorial split and excluded
    from the primary single-gene split. Pass ``source_verification`` from
    :func:`verify_profile_dataset_source` to bind verified source provenance
    into the manifest digest for passed split-generation receipts.
    """
    if not isinstance(dataset_id, str) or dataset_id not in PROFILE_DEFAULT_SEEDS:
        raise ValueError(f"unsupported profile dataset_id: {dataset_id!r}")
    resolved_seed = PROFILE_DEFAULT_SEEDS[dataset_id] if seed is None else seed
    if isinstance(resolved_seed, bool) or not isinstance(resolved_seed, int) or resolved_seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if not (0.0 < train_gene_set_size < 1.0) or not (0.0 < val_train_fraction < 1.0):
        raise ValueError("split fractions must be strictly in (0, 1)")

    # Preserve input order while deduplicating cleanly.
    unique_conditions = list(dict.fromkeys(conditions))
    singles: list[str] = []
    doubles: list[str] = []
    for cond in unique_conditions:
        kind = classify_perturbation(cond)
        if kind == "single":
            singles.append(cond)
        elif kind == "double":
            doubles.append(cond)

    if len(singles) < 5:
        raise ValueError(
            f"dataset {dataset_id!r} requires at least 5 single-gene perturbations "
            f"(>= 1 train, >= 2 val, >= 2 test); got {len(singles)}"
        )

    # Exact two-stage call matching cell-gears 0.1.2 DataSplitter.split_data(
    # split_type='simulation_single', seed=seed, train_gene_set_size=0.75).
    train_and_val, test_perts = _gears_simulation_split_single_step(
        singles,
        train_gene_set_size=train_gene_set_size,
        seed=resolved_seed,
    )
    train_perts, val_perts = _gears_simulation_split_single_step(
        train_and_val,
        train_gene_set_size=val_train_fraction,
        seed=resolved_seed,
    )
    if len(train_perts) < 1 or len(val_perts) < 2 or len(test_perts) < 2:
        raise ValueError(
            f"dataset {dataset_id!r} split produced unusable partition sizes "
            f"(train={len(train_perts)}, val={len(val_perts)}, test={len(test_perts)}); "
            "both val and test require at least 2 perturbations for PDS"
        )

    members = (
        tuple(ProfileSplitMember(pert=p, split="train", pert_type="single") for p in sorted(train_perts))
        + tuple(ProfileSplitMember(pert=p, split="val", pert_type="single") for p in sorted(val_perts))
        + tuple(ProfileSplitMember(pert=p, split="test", pert_type="single") for p in sorted(test_perts))
    )
    return ProfileSplitManifest(
        unit_id=profile_unit_id(dataset_id, resolved_seed),
        dataset_id=dataset_id,
        cell_line=PROFILE_CELL_LINES[dataset_id],
        seed=resolved_seed,
        members=members,
        combinatorial_perturbations=tuple(sorted(doubles)),
        source_verification=source_verification,
    )


def build_split_generation_receipt(
    manifests: Sequence[ProfileSplitManifest],
    *,
    registry: ProfileSourceRegistry | None = None,
    source_verifications: Mapping[str, ProfileSourceVerification] | None = None,
) -> ProfileSplitGenerationReceipt:
    """Build a passed fixed-seed split generation receipt across all 5 datasets.

    Every manifest must use its canonical default seed, cover all 5 datasets in
    ``PROFILE_DATASET_IDS`` without duplicates, and carry observed
    :class:`ProfileSourceVerification` evidence matching the pinned
    :class:`ProfileSourceRegistry` (including ``extracted_h5ad_verified=True``
    for archive datasets such as ``norman_k562``).
    """
    resolved_registry = registry if registry is not None else load_profile_source_registry()
    seen_datasets: set[str] = set()
    units: list[ProfileSplitGenerationUnit] = []
    for manifest in manifests:
        if manifest.dataset_id in seen_datasets:
            raise ValueError(f"duplicate dataset_id in split manifests: {manifest.dataset_id!r}")
        seen_datasets.add(manifest.dataset_id)
        expected_seed = PROFILE_DEFAULT_SEEDS[manifest.dataset_id]
        if manifest.seed != expected_seed:
            raise ValueError(
                f"{manifest.dataset_id} passed split receipt requires fixed seed={expected_seed}; "
                f"got seed={manifest.seed}"
            )
        verification = manifest.source_verification
        if verification is None:
            raise ValueError(
                f"manifest {manifest.unit_id!r} lacks observed source_verification; "
                "call verify_profile_dataset_source(...) and pass source_verification "
                "to generate_single_gene_split(...) before building a passed receipt"
            )
        if not isinstance(verification, ProfileSourceVerification):
            raise TypeError("manifest.source_verification must be a ProfileSourceVerification")
        if source_verifications is not None:
            if manifest.dataset_id not in source_verifications:
                raise ValueError(
                    f"source_verifications is missing dataset {manifest.dataset_id!r}"
                )
            if source_verifications[manifest.dataset_id] != verification:
                raise ValueError(
                    f"source_verifications[{manifest.dataset_id!r}] does not match "
                    "manifest.source_verification"
                )

        entry = resolved_registry.by_dataset(manifest.dataset_id)
        if verification.source_id != entry.source_id:
            raise ValueError(f"{manifest.dataset_id} verification source_id mismatch")
        if verification.observed_size != entry.expected_size:
            raise ValueError(f"{manifest.dataset_id} verification observed_size mismatch")
        if verification.observed_sha256 != entry.sha256:
            raise ValueError(f"{manifest.dataset_id} verification observed_sha256 mismatch")
        if verification.observed_inner_h5ad_sha256 != entry.inner_h5ad_sha256:
            raise ValueError(
                f"{manifest.dataset_id} verification observed_inner_h5ad_sha256 mismatch"
            )
        if entry.inner_h5ad_sha256 is not None and verification.extracted_h5ad_verified is not True:
            raise ValueError(
                f"{manifest.dataset_id} requires extracted_h5ad_path verification "
                "(extracted_h5ad_verified=True) before emitting a passed split receipt"
            )

        units.append(
            ProfileSplitGenerationUnit(
                unit_id=manifest.unit_id,
                dataset_id=manifest.dataset_id,
                seed=manifest.seed,
                input_dataset_digest=verification.dataset_digest,
                output_manifest_digest=manifest.digest,
                train_count=len(manifest.perturbations_for("train")),
                val_count=len(manifest.perturbations_for("val")),
                test_count=len(manifest.perturbations_for("test")),
                combinatorial_count=len(manifest.combinatorial_perturbations),
            )
        )
    missing_datasets = set(PROFILE_DATASET_IDS) - seen_datasets
    if missing_datasets:
        raise ValueError(
            "passed split generation receipt requires all 5 profile datasets; "
            f"missing {sorted(missing_datasets)}"
        )
    return ProfileSplitGenerationReceipt(
        source_registry_digest=resolved_registry.digest,
        units=tuple(units),
    )


def build_profile_task_package(
    *,
    manifest: ProfileSplitManifest,
    gene_names: Sequence[str],
    split: Literal["val", "test"] = "test",
    registry: ProfileSourceRegistry | None = None,
    top_k_de: int = 20,
    de_selection_method: DESelectionMethod = "ttest",
    de_exclude_dropouts: bool = False,
    des_status: DESStatus = "deferred",
    evaluator_contract_digest: str | None = None,
) -> ProfileTaskPackage:
    """Build a label-free public ProfileTaskPackage from a split manifest."""
    resolved_registry = registry if registry is not None else load_profile_source_registry()
    gene_digest = compute_gene_axis_digest(gene_names)
    resolved_contract = (
        evaluator_contract_digest
        if evaluator_contract_digest is not None
        else profile_evaluator_contract_digest(
            top_k_de=top_k_de,
            de_selection_method=de_selection_method,
            des_status=des_status,
            de_exclude_dropouts=de_exclude_dropouts,
        )
    )
    return ProfileTaskPackage(
        unit_id=manifest.unit_id,
        dataset_id=manifest.dataset_id,
        cell_line=manifest.cell_line,
        split=split,
        seed=manifest.seed,
        gene_axis_digest=gene_digest,
        n_genes=len(gene_names),
        evaluation_index=manifest.perturbations_for(split),
        train_perturbation_ids=manifest.perturbations_for("train"),
        combinatorial_perturbation_ids=manifest.combinatorial_perturbations,
        split_manifest_digest=manifest.digest,
        source_registry_digest=resolved_registry.digest,
        evaluator_contract_digest=resolved_contract,
        top_k_de=top_k_de,
        de_selection_method=de_selection_method,
        de_exclude_dropouts=de_exclude_dropouts,
        des_status=des_status,
    )


__all__ = [
    "CONTROL_TOKENS",
    "build_profile_task_package",
    "build_split_generation_receipt",
    "classify_perturbation",
    "extract_single_gene",
    "generate_single_gene_split",
    "verify_profile_dataset_source",
]
