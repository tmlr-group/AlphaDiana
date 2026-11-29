"""Tests for profile source registry, fixed-seed splits, receipts, and bindings."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

from alphadiana.data_preprocess.bio.profile import (
    PROFILE_CELL_LINES,
    PROFILE_DATASET_IDS,
    PROFILE_DEFAULT_SEEDS,
    PROFILE_EVALUATOR_CONTRACT_DIGEST,
    PROFILE_SOURCE_BY_DATASET,
    ProfileEvaluatorBinding,
    ProfileSourceEntry,
    ProfileSourcePolicy,
    ProfileSourceRegistry,
    build_baseline_submission,
    build_profile_evaluator_image,
    build_profile_final_evaluator,
    build_profile_task_package,
    build_profile_validation_evaluator,
    build_protected_profile_bundle,
    build_split_generation_receipt,
    canonical_profile_grader_bundle_digest,
    check_cell_mean_metric_validity,
    classify_perturbation,
    compute_cell_mean_predictions,
    compute_train_mean_predictions,
    generate_single_gene_split,
    load_profile_source_registry,
    profile_evaluator_contract_digest,
    render_profile_containerfile,
    validate_protected_profile_bundle,
    verify_profile_dataset_source,
)
from alphadiana.scorer.bio import load_packaged_profile_grading_config, select_de_genes
from alphadiana.scorer.bio.profile_entrypoint import evaluate_profile_request


def test_source_registry_pins_all_five_datasets_including_norman() -> None:
    registry = load_profile_source_registry()
    for dataset_id in PROFILE_DATASET_IDS:
        entry = registry.by_dataset(dataset_id)
        assert entry.identity_status == "verified"
        assert entry.sha256.startswith("sha256:") and len(entry.sha256) == 71

    norman = registry.by_dataset("norman_k562")
    assert norman.filename == "norman.zip"
    assert norman.expected_size == 168758985
    assert norman.inner_h5ad_sha256 is not None
    assert norman.inner_h5ad_sha256.startswith("sha256:")


def test_norman_single_gene_split_preserves_doubles_and_is_fixed_seed_deterministic() -> None:
    singles = [f"GENE{i:03d}+ctrl" for i in range(40)]
    doubles = [f"GENE{i:03d}+GENE{i + 1:03d}" for i in range(15)]
    conditions = ["ctrl", *singles, *doubles]

    assert classify_perturbation("ctrl") == "control"
    assert classify_perturbation("GENE001+ctrl") == "single"
    assert classify_perturbation("ctrl+GENE001") == "single"
    assert classify_perturbation("GENE001+GENE002") == "double"

    m1 = generate_single_gene_split(
        dataset_id="norman_k562",
        conditions=conditions,
        seed=PROFILE_DEFAULT_SEEDS["norman_k562"],
    )
    m2 = generate_single_gene_split(
        dataset_id="norman_k562",
        conditions=list(reversed(conditions)),
        seed=42,
    )
    assert m1.seed == 42
    assert m1 == m2
    assert m1.digest == m2.digest
    assert len(m1.combinatorial_perturbations) == 15
    assert set(m1.combinatorial_perturbations) == set(doubles)
    primary_perts = {m.pert for m in m1.members}
    assert primary_perts == set(singles)
    assert not (primary_perts & set(doubles))

    # Golden parity check against real cell-gears==0.1.2
    # DataSplitter(adata, split_type="simulation_single").split_data(seed=42, train_gene_set_size=0.75)
    # across BOTH the 0.75 outer test split and the 0.90 inner train/val split,
    # mixing both "GENE+ctrl" and "ctrl+GENE" forms.
    mixed_singles = [
        f"GENE{i:03d}+ctrl" if i % 5 != 0 else f"ctrl+GENE{i:03d}" for i in range(40)
    ]
    golden = generate_single_gene_split(
        dataset_id="norman_k562",
        conditions=["ctrl", *mixed_singles],
        seed=42,
    )
    assert golden.perturbations_for("val") == ("GENE006+ctrl", "GENE017+ctrl", "GENE026+ctrl")
    assert golden.perturbations_for("test") == (
        "GENE007+ctrl",
        "GENE014+ctrl",
        "GENE018+ctrl",
        "GENE022+ctrl",
        "GENE023+ctrl",
        "GENE028+ctrl",
        "GENE032+ctrl",
        "GENE038+ctrl",
        "ctrl+GENE010",
        "ctrl+GENE020",
    )
    assert len(golden.perturbations_for("train")) == 27

    # Intentional extension for Replogle/Nadig: bare gene symbols and non-targeting controls.
    assert classify_perturbation("non-targeting") == "control"
    assert classify_perturbation("STAT1") == "single"
    bare_split = generate_single_gene_split(
        dataset_id="replogle_k562_essential",
        conditions=["non-targeting", *(f"GENE{i:03d}" for i in range(40))],
        seed=42,
    )
    assert bare_split.perturbations_for("val") == ("GENE006", "GENE017", "GENE026")
    assert bare_split.perturbations_for("test") == (
        "GENE007",
        "GENE010",
        "GENE014",
        "GENE018",
        "GENE020",
        "GENE022",
        "GENE023",
        "GENE028",
        "GENE032",
        "GENE038",
    )

    with pytest.raises(ValueError, match="unsupported profile dataset_id"):
        generate_single_gene_split(dataset_id="unknown_dataset", conditions=["ctrl", *singles])


def _synthetic_source_registry(
    tmp_path: Path,
) -> tuple[ProfileSourceRegistry, dict[str, Path], Path]:
    policy = ProfileSourcePolicy(cache=True, ci_download=False, redistribute=False, user_supplied=True)
    entries: list[ProfileSourceEntry] = []
    paths: dict[str, Path] = {}
    extracted_norman = tmp_path / "norman_extracted.h5ad"
    for dataset_id in PROFILE_DATASET_IDS:
        if dataset_id == "norman_k562":
            inner_bytes = f"h5ad:{dataset_id}".encode()
            extracted_norman.write_bytes(inner_bytes)
            inner_sha = f"sha256:{hashlib.sha256(inner_bytes).hexdigest()}"
            archive = tmp_path / "norman.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("norman/perturb_processed.h5ad", inner_bytes)
            raw = archive.read_bytes()
            paths[dataset_id] = archive
            entries.append(
                ProfileSourceEntry(
                    source_id=PROFILE_SOURCE_BY_DATASET[dataset_id],
                    dataset_id=dataset_id,
                    cell_line=PROFILE_CELL_LINES[dataset_id],
                    role="raw-data",
                    uri="https://example.org/norman.zip",
                    filename="norman.zip",
                    expected_size=len(raw),
                    sha256=f"sha256:{hashlib.sha256(raw).hexdigest()}",
                    inner_h5ad_sha256=inner_sha,
                    identity_status="verified",
                    license_id="CC0-1.0",
                    license_status="known",
                    policy=policy,
                )
            )
        else:
            raw = f"h5ad:{dataset_id}".encode()
            file_path = tmp_path / f"{dataset_id}.h5ad"
            file_path.write_bytes(raw)
            paths[dataset_id] = file_path
            entries.append(
                ProfileSourceEntry(
                    source_id=PROFILE_SOURCE_BY_DATASET[dataset_id],
                    dataset_id=dataset_id,
                    cell_line=PROFILE_CELL_LINES[dataset_id],
                    role="raw-data",
                    uri=f"https://example.org/{dataset_id}.h5ad",
                    filename=file_path.name,
                    expected_size=len(raw),
                    sha256=f"sha256:{hashlib.sha256(raw).hexdigest()}",
                    inner_h5ad_sha256=None,
                    identity_status="verified",
                    license_id="CC-BY-4.0",
                    license_status="known",
                    policy=policy,
                )
            )
    return ProfileSourceRegistry(entries=tuple(entries)), paths, extracted_norman


def test_end_to_end_package_receipt_bundle_and_evaluator_binding(tmp_path: Path) -> None:
    genes = [f"G{i}" for i in range(30)]
    config = load_packaged_profile_grading_config()
    registry, source_paths, extracted_norman = _synthetic_source_registry(tmp_path)
    manifests = []
    for offset, dataset_id in enumerate(PROFILE_DATASET_IDS):
        conds = ["ctrl", *(f"P{i:02d}+ctrl" for i in range(30))]
        if dataset_id == "norman_k562":
            conds.extend(["P00+P01", "P02+P03"])
        verification = verify_profile_dataset_source(
            dataset_id,
            source_paths[dataset_id],
            extracted_h5ad_path=extracted_norman if dataset_id == "norman_k562" else None,
            registry=registry,
        )
        manifest = generate_single_gene_split(
            dataset_id=dataset_id,
            conditions=conds,
            source_verification=verification,
        )
        manifests.append(manifest)

        pkg = build_profile_task_package(
            manifest=manifest,
            gene_names=genes,
            split="test",
            registry=registry,
        )
        pkg_dict = pkg.model_dump(mode="json")
        for forbidden in ("true_profiles", "ctrl_mean", "train_mean", "de_indices"):
            assert forbidden not in pkg_dict

        rng = np.random.default_rng(700 + offset)
        ctrl_cells = np.exp(rng.normal(0.5, 1.0, size=(8, len(genes))))
        ctrl = ctrl_cells.mean(axis=0)
        train_profiles = {
            p: ctrl + rng.normal(0.0, 0.2, size=len(genes)) for p in pkg.train_perturbation_ids
        }
        train_mean = np.mean(list(train_profiles.values()), axis=0)
        true_profiles: dict[str, np.ndarray] = {}
        de_indices: dict[str, list[int]] = {}
        for p in pkg.evaluation_index:
            pert_cells = ctrl_cells + rng.normal(0.0, 0.3, size=(8, len(genes)))
            true_profiles[p] = pert_cells.mean(axis=0)
            de_indices[p] = select_de_genes(
                ctrl_cells, pert_cells, top_k=pkg.top_k_de, method="ttest"
            ).tolist()

        bundle = build_protected_profile_bundle(
            package=pkg,
            ctrl_mean=ctrl,
            train_mean=train_mean,
            true_profiles=true_profiles,
            de_indices=de_indices,
            config=config,
        )
        cm_sub = build_baseline_submission(
            compute_cell_mean_predictions(ctrl, pkg.evaluation_index),
            pkg.evaluation_index,
            gene_axis_digest=pkg.gene_axis_digest,
            expected_n_genes=pkg.n_genes,
        )
        tm_sub = build_baseline_submission(
            compute_train_mean_predictions(train_profiles, pkg.evaluation_index),
            pkg.evaluation_index,
            gene_axis_digest=pkg.gene_axis_digest,
            expected_n_genes=pkg.n_genes,
        )
        result = evaluate_profile_request(
            bundle,
            {
                "schema_version": 1,
                "submissions": {"cell_mean": cm_sub.to_wire(), "train_mean": tm_sub.to_wire()},
            },
        )
        assert result["aggregates"]["cell_mean"] == result["baselines"]["cell_mean"]
        assert result["aggregates"]["train_mean"] == result["baselines"]["train_mean"]

    receipt = build_split_generation_receipt(manifests, registry=registry)
    assert len(receipt.units) == 5
    assert receipt.digest.startswith("sha256:")

    # Containerfile and stage-separated evaluator binding verification (F6).
    val_pkg = build_profile_task_package(manifest=manifests[0], gene_names=genes, split="val")
    test_pkg = build_profile_task_package(manifest=manifests[0], gene_names=genes, split="test")
    grader_digest = canonical_profile_grader_bundle_digest()
    assert grader_digest.startswith("sha256:")
    containerfile = render_profile_containerfile(
        base_image=f"docker.io/library/python@sha256:{'b' * 64}",
        unit_id=test_pkg.unit_id,
        task_package_digest=test_pkg.digest,
        evaluator_contract_digest=test_pkg.evaluator_contract_digest,
        grader_bundle_digest=grader_digest,
        grading_config_digest=config.digest,
        gene_axis_digest=test_pkg.gene_axis_digest,
    )
    assert "/opt/profile-pred/bin/evaluate" in containerfile

    val_binding = ProfileEvaluatorBinding(
        unit_id=val_pkg.unit_id,
        task_package_digest=val_pkg.digest,
        evaluator_contract_digest=val_pkg.evaluator_contract_digest,
        grading_config_digest=config.digest,
        gene_axis_digest=val_pkg.gene_axis_digest,
        image_reference=f"localhost/profile-val-eval@sha256:{'d' * 64}",
    )
    val_binding_path = tmp_path / "val_evaluator_binding.json"
    val_binding_path.write_text(val_binding.model_dump_json(), encoding="utf-8")

    test_binding = ProfileEvaluatorBinding(
        unit_id=test_pkg.unit_id,
        task_package_digest=test_pkg.digest,
        evaluator_contract_digest=test_pkg.evaluator_contract_digest,
        grading_config_digest=config.digest,
        gene_axis_digest=test_pkg.gene_axis_digest,
        image_reference=f"localhost/profile-test-eval@sha256:{'c' * 64}",
    )
    test_binding_path = tmp_path / "test_evaluator_binding.json"
    test_binding_path.write_text(test_binding.model_dump_json(), encoding="utf-8")

    validator = build_profile_validation_evaluator(val_pkg, val_binding_path, config=config)
    assert validator.budget.remaining == 16
    final_eval = build_profile_final_evaluator(
        test_pkg, test_binding_path, tmp_path / "ledger", config=config
    )
    assert final_eval.evaluation_index == test_pkg.evaluation_index

    # Cross-stage packages must be rejected so test truth cannot use validation budget.
    with pytest.raises(ValueError, match="requires split='val'"):
        build_profile_validation_evaluator(test_pkg, test_binding_path, config=config)
    with pytest.raises(ValueError, match="requires split='test'"):
        build_profile_final_evaluator(
            val_pkg, val_binding_path, tmp_path / "ledger_val", config=config
        )

    # Mismatched task package fails closed.
    other_val_pkg = build_profile_task_package(
        manifest=manifests[1], gene_names=genes, split="val"
    )
    with pytest.raises(ValueError, match="does not match"):
        build_profile_validation_evaluator(other_val_pkg, val_binding_path, config=config)


def test_evaluator_image_rejects_stale_or_mismatched_bundle_before_build(
    tmp_path: Path, monkeypatch
) -> None:
    """Regression test for F2 & F10: bundle contents must agree with package and config."""
    genes = [f"G{i}" for i in range(30)]
    config = load_packaged_profile_grading_config()
    conds = ["ctrl", *(f"P{i:02d}+ctrl" for i in range(30))]
    manifest = generate_single_gene_split(dataset_id="norman_k562", conditions=conds)
    pkg = build_profile_task_package(
        manifest=manifest,
        gene_names=genes,
        split="test",
        de_selection_method="abs_delta",
    )

    rng = np.random.default_rng(42)
    ctrl = np.exp(rng.normal(0.5, 1.0, size=len(genes)))
    train_mean = ctrl + rng.normal(0.0, 0.1, size=len(genes))
    true_profiles = {
        p: ctrl + rng.normal(0.0, 0.3, size=len(genes)) for p in pkg.evaluation_index
    }
    valid_bundle = build_protected_profile_bundle(
        package=pkg,
        ctrl_mean=ctrl,
        train_mean=train_mean,
        true_profiles=true_profiles,
        config=config,
    )

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("podman must not run on invalid bundle"),
    )

    stale_topk = dict(valid_bundle)
    stale_topk["top_k_de"] = 3
    stale_topk["de_indices"] = {p: [0, 1, 2] for p in pkg.evaluation_index}
    with pytest.raises(ValueError, match="top_k_de"):
        build_profile_evaluator_image(
            package=pkg,
            bundle=stale_topk,
            base_image=f"docker.io/library/python@sha256:{'a' * 64}",
            image_name="localhost/profile-eval",
            output_root=tmp_path,
            config=config,
        )

    stale_digest = dict(valid_bundle)
    stale_digest["grading_config_digest"] = f"sha256:{'f' * 64}"
    with pytest.raises(ValueError, match="grading_config_digest"):
        validate_protected_profile_bundle(stale_digest, package=pkg, config=config)

    reordered = dict(valid_bundle)
    reordered["perturbation_ids"] = list(reversed(pkg.evaluation_index))
    with pytest.raises(ValueError, match="perturbation_ids"):
        validate_protected_profile_bundle(reordered, package=pkg, config=config)


def test_bundle_rejects_complex_vectors_and_enforces_de_contract() -> None:
    """Regression tests for F9 (complex ground-truth vectors) and F10 (DE contract binding)."""
    genes = [f"G{i}" for i in range(25)]
    config = load_packaged_profile_grading_config()
    conds = ["ctrl", *(f"P{i:02d}+ctrl" for i in range(24))]
    manifest = generate_single_gene_split(dataset_id="norman_k562", conditions=conds)

    default_pkg = build_profile_task_package(manifest=manifest, gene_names=genes, split="test")
    abs_pkg = build_profile_task_package(
        manifest=manifest,
        gene_names=genes,
        split="test",
        de_selection_method="abs_delta",
    )
    assert default_pkg.evaluator_contract_digest == PROFILE_EVALUATOR_CONTRACT_DIGEST
    assert abs_pkg.evaluator_contract_digest != PROFILE_EVALUATOR_CONTRACT_DIGEST

    # F10: mismatched evaluator_contract_digest is rejected by ProfileTaskPackage.
    with pytest.raises(ValueError, match="evaluator_contract_digest"):
        build_profile_task_package(
            manifest=manifest,
            gene_names=genes,
            split="test",
            de_selection_method="abs_delta",
            evaluator_contract_digest=PROFILE_EVALUATOR_CONTRACT_DIGEST,
        )
    assert profile_evaluator_contract_digest(de_selection_method="abs_delta") != (
        profile_evaluator_contract_digest(de_selection_method="ttest")
    )

    rng = np.random.default_rng(11)
    ctrl = np.exp(rng.normal(0.5, 1.0, size=len(genes)))
    train_mean = ctrl + 0.1
    true_profiles = {p: ctrl + rng.normal(0.0, 0.3, size=len(genes)) for p in abs_pkg.evaluation_index}

    # F10: default ttest package cannot omit reference de_indices.
    with pytest.raises(ValueError, match="requires explicit reference de_indices"):
        build_protected_profile_bundle(
            package=default_pkg,
            ctrl_mean=ctrl,
            train_mean=train_mean,
            true_profiles=true_profiles,
            config=config,
        )

    # F10: abs_delta rejects explicit de_indices that disagree with |mu_true - mu_ctrl|.
    bad_de = {p: list(range(abs_pkg.top_k_de)) for p in abs_pkg.evaluation_index}
    with pytest.raises(ValueError, match="abs_delta"):
        build_protected_profile_bundle(
            package=abs_pkg,
            ctrl_mean=ctrl,
            train_mean=train_mean,
            true_profiles=true_profiles,
            de_indices=bad_de,
            config=config,
        )

    # F9: complex arrays (including non-finite imaginary parts) fail with TypeError.
    complex_vec = ctrl.astype(np.complex128) + np.complex128(complex(0.0, float("inf")))
    with pytest.raises(TypeError, match="real numbers"):
        build_protected_profile_bundle(
            package=abs_pkg,
            ctrl_mean=complex_vec,
            train_mean=train_mean,
            true_profiles=true_profiles,
            config=config,
        )
    with pytest.raises(TypeError, match="real numbers"):
        build_protected_profile_bundle(
            package=abs_pkg,
            ctrl_mean=ctrl,
            train_mean=complex_vec,
            true_profiles=true_profiles,
            config=config,
        )
    bad_true = dict(true_profiles)
    first_pert = abs_pkg.evaluation_index[0]
    bad_true[first_pert] = true_profiles[first_pert].astype(np.complex128) + 1j
    with pytest.raises(TypeError, match="real numbers"):
        build_protected_profile_bundle(
            package=abs_pkg,
            ctrl_mean=ctrl,
            train_mean=train_mean,
            true_profiles=bad_true,
            config=config,
        )
    with pytest.raises(TypeError, match="real numbers"):
        check_cell_mean_metric_validity(
            ctrl_mean=complex_vec,
            true_profiles=np.vstack(list(true_profiles.values())),
            de_indices=[list(range(20)) for _ in true_profiles],
            min_all_gene_pearson=0.5,
        )


def test_source_verification_and_split_receipt_provenance(tmp_path: Path) -> None:
    """Regression test for F11 & P2/P3: passed split receipts require verified source bytes,
    extracted H5AD verification for archives, fixed default seeds, and all 5 datasets."""
    from alphadiana.data_preprocess.bio.profile import (
        ProfileSplitManifest,
        ProfileSplitMember,
    )

    registry, paths, extracted_ok = _synthetic_source_registry(tmp_path)
    conds = ["ctrl", *(f"P{i:02d}+ctrl" for i in range(24))]

    unverified = generate_single_gene_split(dataset_id="norman_k562", conditions=conds)
    with pytest.raises(ValueError, match="source_verification"):
        build_split_generation_receipt([unverified], registry=registry)

    # Archive verified without extracted_h5ad_path sets extracted_h5ad_verified=False
    # and must be rejected when building a passed split generation receipt.
    archive_only = verify_profile_dataset_source(
        "norman_k562",
        paths["norman_k562"],
        registry=registry,
    )
    assert archive_only.extracted_h5ad_verified is False

    verified_norman = verify_profile_dataset_source(
        "norman_k562",
        paths["norman_k562"],
        extracted_h5ad_path=extracted_ok,
        registry=registry,
    )
    assert verified_norman.extracted_h5ad_verified is True
    assert verified_norman.dataset_digest == registry.by_dataset("norman_k562").inner_h5ad_sha256

    all_manifests = []
    for ds in PROFILE_DATASET_IDS:
        ver = (
            verified_norman
            if ds == "norman_k562"
            else verify_profile_dataset_source(ds, paths[ds], registry=registry)
        )
        all_manifests.append(
            generate_single_gene_split(dataset_id=ds, conditions=conds, source_verification=ver)
        )

    # Incomplete (< 5 datasets) receipt must fail.
    with pytest.raises(ValueError, match="requires all 5 profile datasets"):
        build_split_generation_receipt(all_manifests[:4], registry=registry)

    # Skipping extracted_h5ad_path on norman_k562 must fail receipt construction.
    unextracted_manifests = [
        generate_single_gene_split(
            dataset_id="norman_k562", conditions=conds, source_verification=archive_only
        )
        if m.dataset_id == "norman_k562"
        else m
        for m in all_manifests
    ]
    with pytest.raises(ValueError, match="extracted_h5ad_verified=True"):
        build_split_generation_receipt(unextracted_manifests, registry=registry)

    # Non-default seed must fail passed receipt construction.
    non_default_seed_manifests = [
        generate_single_gene_split(
            dataset_id="norman_k562",
            conditions=conds,
            seed=99,
            source_verification=verified_norman,
        )
        if m.dataset_id == "norman_k562"
        else m
        for m in all_manifests
    ]
    with pytest.raises(ValueError, match="requires fixed seed=42"):
        build_split_generation_receipt(non_default_seed_manifests, registry=registry)

    # Manual manifest leaking a training gene into test under an alias ("G0+ctrl" vs "ctrl+G0") fails.
    with pytest.raises(ValueError, match="pairwise disjoint"):
        ProfileSplitManifest(
            unit_id="norman_k562-seed42",
            dataset_id="norman_k562",
            cell_line="K562",
            seed=42,
            members=(
                ProfileSplitMember(pert="G0+ctrl", split="train"),
                ProfileSplitMember(pert="G1+ctrl", split="val"),
                ProfileSplitMember(pert="G2+ctrl", split="val"),
                ProfileSplitMember(pert="ctrl+G0", split="test"),
                ProfileSplitMember(pert="G3+ctrl", split="test"),
            ),
        )

    # Double perturbation disguised as single in members fails.
    with pytest.raises(ValueError, match="not a single-gene perturbation"):
        ProfileSplitManifest(
            unit_id="norman_k562-seed42",
            dataset_id="norman_k562",
            cell_line="K562",
            seed=42,
            members=(
                ProfileSplitMember(pert="G0+G1", split="train"),
                ProfileSplitMember(pert="G2+ctrl", split="val"),
                ProfileSplitMember(pert="G3+ctrl", split="val"),
                ProfileSplitMember(pert="G4+ctrl", split="test"),
                ProfileSplitMember(pert="G5+ctrl", split="test"),
            ),
        )

    # Custom registry with duplicate dataset_id fails validation.
    dup_entry = registry.entries[0].model_copy(update={"source_id": "extra-dup-source"})
    with pytest.raises(ValueError, match="duplicate dataset_id"):
        ProfileSourceRegistry(entries=(*registry.entries, dup_entry))

    extracted_bad = tmp_path / "extracted_bad.h5ad"
    extracted_bad.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="extracted H5AD sha256 mismatch"):
        verify_profile_dataset_source(
            "norman_k562",
            paths["norman_k562"],
            extracted_h5ad_path=extracted_bad,
            registry=registry,
        )

    symlink_src = tmp_path / "norman_link.zip"
    symlink_src.symlink_to(paths["norman_k562"])
    with pytest.raises(ValueError, match="not a symlink"):
        verify_profile_dataset_source("norman_k562", symlink_src, registry=registry)

    # Corrupted bytes with identical byte length fail SHA-256 verification.
    corrupt_k562 = tmp_path / "corrupt_k562.h5ad"
    orig = paths["replogle_k562_essential"].read_bytes()
    corrupt_k562.write_bytes(b"X" + orig[1:])
    with pytest.raises(ValueError, match="sha256 mismatch"):
        verify_profile_dataset_source("replogle_k562_essential", corrupt_k562, registry=registry)


def test_public_profile_contracts_do_not_import_numpy_or_scipy() -> None:
    """Regression test for F12: public contract imports must not require NumPy/SciPy."""
    probe = (
        "import sys\n"
        "for mod in ('numpy', 'scipy', 'scipy.stats', 'pandas', 'pyarrow', 'anndata'):\n"
        "    sys.modules[mod] = None\n"
        "from alphadiana.data_preprocess.bio.profile import (\n"
        "    PROFILE_EVALUATOR_CONTRACT_DIGEST,\n"
        "    ProfileEvaluatorBinding,\n"
        "    ProfileSourceRegistry,\n"
        "    ProfileSourceVerification,\n"
        "    ProfileTaskPackage,\n"
        "    load_profile_source_registry,\n"
        "    profile_evaluator_contract_digest,\n"
        "    verify_profile_dataset_source,\n"
        ")\n"
        "reg = load_profile_source_registry()\n"
        "assert len(reg.entries) >= 5\n"
        "assert PROFILE_EVALUATOR_CONTRACT_DIGEST == profile_evaluator_contract_digest()\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_split_generation_rejects_singleton_held_out_partitions() -> None:
    """Regression test for F18: val and test splits must each contain >= 2 perturbations."""
    six_singles = ["ctrl", *(f"G{i}+ctrl" for i in range(6))]
    with pytest.raises(ValueError, match="at least 2 perturbations for PDS"):
        generate_single_gene_split(dataset_id="norman_k562", conditions=six_singles)


def test_de_exclude_dropouts_contract_package_and_bundle_enforcement() -> None:
    """Bind de_exclude_dropouts into contract digest, ProfileTaskPackage, and protected bundle."""
    d_false_1 = profile_evaluator_contract_digest(de_exclude_dropouts=False)
    d_false_2 = profile_evaluator_contract_digest(de_exclude_dropouts=False)
    d_true_1 = profile_evaluator_contract_digest(de_exclude_dropouts=True)
    d_true_2 = profile_evaluator_contract_digest(de_exclude_dropouts=True)
    assert d_false_1 == d_false_2 == PROFILE_EVALUATOR_CONTRACT_DIGEST
    assert d_true_1 == d_true_2
    assert d_false_1 != d_true_1

    with pytest.raises(TypeError, match="de_exclude_dropouts must be a bool"):
        profile_evaluator_contract_digest(de_exclude_dropouts=0)  # type: ignore[arg-type]

    # Constructed 25-gene example where gene 0 has a huge dropout delta (mu_true == 0, mu_ctrl > 0).
    genes = [f"G{i}" for i in range(25)]
    config = load_packaged_profile_grading_config()
    conds = ["ctrl", *(f"P{i:02d}+ctrl" for i in range(24))]
    manifest = generate_single_gene_split(dataset_id="norman_k562", conditions=conds)

    pkg_false = build_profile_task_package(
        manifest=manifest,
        gene_names=genes,
        split="test",
        de_selection_method="abs_delta",
        de_exclude_dropouts=False,
    )
    pkg_true = build_profile_task_package(
        manifest=manifest,
        gene_names=genes,
        split="test",
        de_selection_method="abs_delta",
        de_exclude_dropouts=True,
    )
    assert pkg_false.de_exclude_dropouts is False
    assert pkg_true.de_exclude_dropouts is True
    assert pkg_false.evaluator_contract_digest != pkg_true.evaluator_contract_digest

    # Task package whose de_exclude_dropouts disagrees with evaluator_contract_digest is rejected.
    with pytest.raises(ValueError, match="evaluator_contract_digest"):
        build_profile_task_package(
            manifest=manifest,
            gene_names=genes,
            split="test",
            de_selection_method="abs_delta",
            de_exclude_dropouts=True,
            evaluator_contract_digest=pkg_false.evaluator_contract_digest,
        )

    ctrl = np.linspace(1.0, 2.0, len(genes), dtype=np.float64)
    ctrl[0] = 10.0  # Dropout gene 0: mu_ctrl=10.0, mu_true=0.0 => |delta|=10.0 (largest overall)
    train_mean = ctrl + 0.05
    true_profiles: dict[str, np.ndarray] = {}
    for idx_p, pert in enumerate(pkg_false.evaluation_index):
        vec = ctrl + 0.05 * (idx_p + 1) * np.linspace(0.1, 1.0, len(genes))
        vec[0] = 0.0  # Dropout zero in perturbed cells
        true_profiles[pert] = vec

    bundle_false = build_protected_profile_bundle(
        package=pkg_false,
        ctrl_mean=ctrl,
        train_mean=train_mean,
        true_profiles=true_profiles,
        config=config,
    )
    bundle_true = build_protected_profile_bundle(
        package=pkg_true,
        ctrl_mean=ctrl,
        train_mean=train_mean,
        true_profiles=true_profiles,
        config=config,
    )
    assert bundle_false["de_exclude_dropouts"] is False
    assert bundle_true["de_exclude_dropouts"] is True
    for pert in pkg_false.evaluation_index:
        assert 0 in bundle_false["de_indices"][pert]  # type: ignore[index]
        assert 0 not in bundle_true["de_indices"][pert]  # type: ignore[index]

    # Bundle validator rejects mismatched de_exclude_dropouts or unknown extra keys.
    mismatched_bundle = dict(bundle_false)
    mismatched_bundle["de_exclude_dropouts"] = True
    with pytest.raises(ValueError, match="de_exclude_dropouts"):
        validate_protected_profile_bundle(mismatched_bundle, package=pkg_false, config=config)

    with pytest.raises(ValueError, match="de_exclude_dropouts"):
        validate_protected_profile_bundle(bundle_true, package=pkg_false, config=config)

    extra_bundle = dict(bundle_false)
    extra_bundle["rogue_extra_key"] = True
    with pytest.raises(ValueError, match="unexpected schema"):
        validate_protected_profile_bundle(extra_bundle, package=pkg_false, config=config)

    # Entrypoint honors de_exclude_dropouts when de_indices is None on abs_delta bundles.
    pred_sub = build_baseline_submission(
        true_profiles,
        pkg_true.evaluation_index,
        gene_axis_digest=pkg_true.gene_axis_digest,
        expected_n_genes=pkg_true.n_genes,
    )
    null_de_bundle = dict(bundle_true)
    null_de_bundle["de_indices"] = None
    out = evaluate_profile_request(
        null_de_bundle,
        {"schema_version": 1, "submissions": {"oracle": pred_sub.to_wire()}},
    )
    assert out["aggregates"]["oracle"]["p_delta_top20"] == pytest.approx(1.0)
