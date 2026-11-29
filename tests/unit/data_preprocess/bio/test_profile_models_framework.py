"""Unit tests for Item 2: ProfileModelSpec, ProfilePredictor, train-only loader, and E2E flow."""

from __future__ import annotations

import io
import json
from importlib.resources import as_file, files
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from alphadiana.data_preprocess.bio.profile import (
    PROFILE_EVALUATOR_CONTRACT_DIGEST,
    build_profile_task_package,
    build_protected_profile_bundle,
    generate_single_gene_split,
)
from alphadiana.data_preprocess.bio.profile_models import (
    ProfileModelSpec,
    ProfilePredictor,
    TrainMeanDummyPredictor,
    load_profile_model_spec,
    load_train_only_h5ad,
    save_profile_model_spec,
    select_train_only_cells,
)
from alphadiana.scorer.bio import (
    FinalProfileEvaluationBundle,
    ProfileSubmission,
    TestOnceLedger,
    ValidationBudget,
    evaluate_profile_validation,
    load_packaged_profile_grading_config,
    select_de_genes,
)
from alphadiana.scorer.bio.profile_entrypoint import (
    evaluate_profile_request,
)
from alphadiana.scorer.bio.profile_entrypoint import (
    main as entrypoint_main,
)


def _build_synthetic_anndata(tmp_path: Path, seed: int = 123):
    rng = np.random.default_rng(seed)
    n_genes = 25
    gene_names = [f"GENE{i:03d}" for i in range(n_genes)]
    perts = [f"GENE{i:03d}+ctrl" for i in range(18)]
    doubles = ["GENE000+GENE001"]

    rows: list[np.ndarray] = []
    obs_cond: list[str] = []
    ctrl_base = rng.uniform(1.0, 3.0, size=n_genes)

    # 8 control cells
    for _ in range(8):
        rows.append(np.maximum(ctrl_base + rng.normal(scale=0.1, size=n_genes), 0.0))
        obs_cond.append("ctrl")

    # 5 cells per single perturbation + 4 cells for one double perturbation
    for idx, p in enumerate(perts):
        shift = rng.normal(scale=0.4, size=n_genes)
        shift[idx % n_genes] += 1.5
        for _ in range(5):
            rows.append(np.maximum(ctrl_base + shift + rng.normal(scale=0.1, size=n_genes), 0.0))
            obs_cond.append(p)

    for _ in range(4):
        rows.append(np.maximum(ctrl_base + rng.normal(scale=0.3, size=n_genes), 0.0))
        obs_cond.append(doubles[0])

    x = np.vstack(rows).astype(np.float64)
    adata = ad.AnnData(
        X=x,
        obs=pd.DataFrame({"condition": obs_cond}),
        var=pd.DataFrame({"gene_name": gene_names}),
    )
    h5ad_path = tmp_path / "norman_synth.h5ad"
    adata.write_h5ad(h5ad_path)

    manifest = generate_single_gene_split(
        dataset_id="norman_k562",
        conditions=obs_cond,
        seed=42,
    )
    return h5ad_path, adata, manifest, gene_names


def _sample_spec(train_data) -> ProfileModelSpec:
    return ProfileModelSpec(
        id="dummy-train-mean-norman_k562",
        family="dummy",
        dataset_id="norman_k562",
        upstream_package="alphadiana",
        upstream_version="0.2.3",
        upstream_commit="4307ea05",
        hyperparameters={"mode": "train_mean", "k": 10},
        training_seed=0,
        split_manifest_digest=train_data.split_manifest_digest,
        gene_axis_digest=train_data.gene_axis_digest,
        gene_embedding_digest=None,
        train_data_digest=train_data.train_data_digest,
        evaluator_contract_digest=PROFILE_EVALUATOR_CONTRACT_DIGEST,
        license_disposition="apache-2.0",
        compute={"device": "cpu", "wall_seconds": 0.01},
    )


def test_profile_model_spec_strict_schema_digest_stability_and_roundtrip(tmp_path: Path) -> None:
    h5ad_path, _, manifest, _ = _build_synthetic_anndata(tmp_path)
    train_data = load_train_only_h5ad(h5ad_path, manifest)

    spec1 = _sample_spec(train_data)
    spec2 = _sample_spec(train_data)
    assert spec1.model_spec_digest == spec2.model_spec_digest
    assert spec1.model_spec_digest.startswith("sha256:") and len(spec1.model_spec_digest) == 71

    # Changing any field changes model_spec_digest.
    spec_diff = spec1.model_copy(update={"training_seed": 1})
    assert spec_diff.model_spec_digest != spec1.model_spec_digest

    # Extra fields and NaN values are forbidden.
    payload = spec1.model_dump(mode="json")
    with pytest.raises(ValidationError):
        ProfileModelSpec.model_validate({**payload, "unexpected_extra": 123})
    with pytest.raises((ValidationError, ValueError)):
        ProfileModelSpec.model_validate({**payload, "hyperparameters": {"bad": float("nan")}})

    # YAML and JSON round-trip + tamper detection.
    yaml_path = tmp_path / "spec.yaml"
    json_path = tmp_path / "spec.json"
    d_yaml = save_profile_model_spec(spec1, yaml_path)
    d_json = save_profile_model_spec(spec1, json_path)
    assert d_yaml == d_json == spec1.model_spec_digest
    assert load_profile_model_spec(yaml_path) == spec1
    assert load_profile_model_spec(json_path) == spec1

    tampered = tmp_path / "tampered.json"
    doc = spec1.to_spec_document()
    doc["model_spec_digest"] = "sha256:" + "0" * 64
    tampered.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="model_spec_digest mismatch"):
        load_profile_model_spec(tampered)


def test_train_only_loader_refuses_val_test_ids_and_digest_tracks_selection(tmp_path: Path) -> None:
    h5ad_path, adata, manifest, gene_names = _build_synthetic_anndata(tmp_path)
    train_perts = manifest.perturbations_for("train")
    val_perts = manifest.perturbations_for("val")
    test_perts = manifest.perturbations_for("test")
    combos = manifest.combinatorial_perturbations

    full_train = load_train_only_h5ad(h5ad_path, manifest)
    assert set(full_train.train_perturbation_ids) == set(train_perts)
    assert set(full_train.train_cell_perturbations) == set(train_perts)
    assert not (set(full_train.train_cell_perturbations) & set(val_perts))
    assert not (set(full_train.train_cell_perturbations) & set(test_perts))
    assert not (set(full_train.train_cell_perturbations) & set(combos))

    # Refuses val, test, and combinatorial IDs explicitly.
    for forbidden in (val_perts[0], test_perts[0], combos[0], "UNKNOWN_GENE+ctrl"):
        with pytest.raises(ValueError, match="refused"):
            load_train_only_h5ad(
                h5ad_path,
                manifest,
                requested_train_perturbations=[*train_perts, forbidden],
            )
        with pytest.raises(ValueError, match="refused"):
            select_train_only_cells(
                x_matrix=adata.X,
                obs_perturbations=adata.obs["condition"].tolist(),
                gene_names=gene_names,
                manifest=manifest,
                control_token="ctrl",
                requested_train_perturbations=[*train_perts, forbidden],
            )

    # Digest changes when cell selection changes (subset of train perturbations or dropped ctrl cell).
    subset_train = load_train_only_h5ad(
        h5ad_path,
        manifest,
        requested_train_perturbations=train_perts[:-1],
    )
    assert subset_train.train_data_digest != full_train.train_data_digest

    # Dropping one control cell changes train_data_digest.
    one_fewer_ctrl = select_train_only_cells(
        x_matrix=adata.X[1:],
        obs_perturbations=adata.obs["condition"].tolist()[1:],
        gene_names=gene_names,
        manifest=manifest,
        control_token="ctrl",
    )
    assert one_fewer_ctrl.train_data_digest != full_train.train_data_digest

    # Relabeling fixed training rows from [A, A, B] to [A, B, B] changes train_data_digest (P2 fix).
    pert_a, pert_b = train_perts[0], train_perts[1]
    fixed_x = np.array(
        [
            [1.0] * len(gene_names),  # ctrl
            [2.0] * len(gene_names),  # train row 1
            [4.0] * len(gene_names),  # train row 2
            [6.0] * len(gene_names),  # train row 3
        ],
        dtype=np.float64,
    )
    data_aab = select_train_only_cells(
        x_matrix=fixed_x,
        obs_perturbations=["ctrl", pert_a, pert_a, pert_b],
        gene_names=gene_names,
        manifest=manifest,
        control_token="ctrl",
        requested_train_perturbations=[pert_a, pert_b],
    )
    data_abb = select_train_only_cells(
        x_matrix=fixed_x,
        obs_perturbations=["ctrl", pert_a, pert_b, pert_b],
        gene_names=gene_names,
        manifest=manifest,
        control_token="ctrl",
        requested_train_perturbations=[pert_a, pert_b],
    )
    assert not np.allclose(data_aab.train_profiles[pert_a], data_abb.train_profiles[pert_a])
    assert data_aab.train_data_digest != data_abb.train_data_digest


def test_h5ad_loader_never_reads_layers_or_heldout_expression_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import h5py
    from scipy import sparse

    _h5ad_path, adata, manifest, _gene_names = _build_synthetic_anndata(tmp_path)
    # Write both a dense and a CSR H5AD with an ancillary layers["counts"] matrix.
    adata.layers["counts"] = adata.X * 10.0
    dense_path = tmp_path / "with_layers_dense.h5ad"
    adata.write_h5ad(dense_path)

    csr_adata = adata.copy()
    csr_adata.X = sparse.csr_matrix(adata.X)
    csr_adata.layers["counts"] = sparse.csr_matrix(adata.X * 10.0)
    csr_path = tmp_path / "with_layers_csr.h5ad"
    csr_adata.write_h5ad(csr_path)

    csc_adata = adata.copy()
    csc_adata.X = sparse.csc_matrix(adata.X)
    csc_adata.layers["counts"] = sparse.csc_matrix(adata.X * 10.0)
    csc_path = tmp_path / "with_layers_csc.h5ad"
    csc_adata.write_h5ad(csc_path)

    obs_cond = adata.obs["condition"].astype(str).to_numpy()
    allowed_set = set(manifest.perturbations_for("train")) | {"ctrl"}
    heldout_rows = {idx for idx, label in enumerate(obs_cond.tolist()) if label not in allowed_set}
    assert heldout_rows

    orig_file_cls = h5py.File

    def _verify_file(path: Path, *, layout: str) -> None:
        accessed_top_keys: list[str] = []
        read_dense_rows: set[int] = set()
        read_sparse_data_slices: list[tuple[int, int]] = []
        read_csr_index_slices: list[tuple[int, int]] = []

        heldout_csr_ranges: list[tuple[int, int]] = []
        heldout_csc_offsets: set[int] = set()
        if layout == "csr":
            with orig_file_cls(path, "r") as raw_f:
                indptr_ref = np.asarray(raw_f["X"]["indptr"][:], dtype=np.int64)
            heldout_csr_ranges = [
                (int(indptr_ref[r]), int(indptr_ref[r + 1]))
                for r in heldout_rows
                if int(indptr_ref[r + 1]) > int(indptr_ref[r])
            ]
        elif layout == "csc":
            with orig_file_cls(path, "r") as raw_f:
                indices_ref = np.asarray(raw_f["X"]["indices"][:], dtype=np.int64)
            heldout_csc_offsets = {
                int(offset)
                for offset, row_idx in enumerate(indices_ref.tolist())
                if row_idx in heldout_rows
            }
            assert heldout_csc_offsets

        class _TrackingDataset:
            def __init__(self, inner: h5py.Dataset, path_name: str) -> None:
                self._inner = inner
                self._path_name = path_name

            def __getattr__(self, item: str):
                return getattr(self._inner, item)

            def __getitem__(self, key):
                if self._path_name == "/X":
                    row_sel = key[0] if isinstance(key, tuple) else key
                    if isinstance(row_sel, slice):
                        read_dense_rows.update(range(row_sel.start or 0, row_sel.stop))
                    else:
                        read_dense_rows.update(int(i) for i in np.asarray(row_sel).tolist())
                elif self._path_name == "/X/data":
                    assert isinstance(key, slice)
                    read_sparse_data_slices.append((key.start or 0, key.stop))
                elif self._path_name == "/X/indices" and layout == "csr":
                    assert isinstance(key, slice)
                    read_csr_index_slices.append((key.start or 0, key.stop))
                return self._inner[key]

        class _TrackingGroup:
            def __init__(self, inner: h5py.Group) -> None:
                self._inner = inner

            def __getattr__(self, item: str):
                return getattr(self._inner, item)

            def __contains__(self, item: str) -> bool:
                return item in self._inner

            def __getitem__(self, key: str):
                val = self._inner[key]
                if isinstance(val, h5py.Dataset):
                    return _TrackingDataset(val, val.name)
                if isinstance(val, h5py.Group):
                    return _TrackingGroup(val)
                return val

        class _TrackingFile:
            def __init__(self, *args, **kwargs) -> None:
                self._inner = orig_file_cls(*args, **kwargs)

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                self._inner.close()

            def __getitem__(self, key):
                if isinstance(key, str):
                    accessed_top_keys.append(key)
                    if key == "layers":
                        raise AssertionError("train-only loader must never open /layers")
                val = self._inner[key]
                if isinstance(val, h5py.Dataset):
                    return _TrackingDataset(val, val.name)
                if isinstance(val, h5py.Group):
                    return _TrackingGroup(val)
                return val

        monkeypatch.setattr(h5py, "File", _TrackingFile)
        monkeypatch.setattr(h5py, "Dataset", (h5py.Dataset, _TrackingDataset))
        monkeypatch.setattr(h5py, "Group", (h5py.Group, _TrackingGroup))
        try:
            loaded = load_train_only_h5ad(path, manifest)
        finally:
            monkeypatch.undo()

        assert "layers" not in accessed_top_keys
        assert set(loaded.train_perturbation_ids) == set(manifest.perturbations_for("train"))
        if layout == "csr":
            assert read_sparse_data_slices and read_csr_index_slices
            for s0, s1 in [*read_sparse_data_slices, *read_csr_index_slices]:
                for h0, h1 in heldout_csr_ranges:
                    assert s1 <= h0 or s0 >= h1, (
                        f"CSR slice [{s0}, {s1}) overlapped held-out range [{h0}, {h1})"
                    )
        elif layout == "csc":
            assert read_sparse_data_slices
            read_offsets: set[int] = set()
            for s0, s1 in read_sparse_data_slices:
                read_offsets.update(range(s0, s1))
            assert read_offsets.isdisjoint(heldout_csc_offsets)
        else:
            assert read_dense_rows
            assert read_dense_rows.isdisjoint(heldout_rows)

    _verify_file(dense_path, layout="dense")
    _verify_file(csr_path, layout="csr")
    _verify_file(csc_path, layout="csc")


def test_h5ad_loader_reads_nullable_string_array_metadata(tmp_path: Path) -> None:
    import h5py

    _h5ad_path, adata, manifest, gene_names = _build_synthetic_anndata(tmp_path)
    obs_cond = adata.obs["condition"].astype(str).tolist()
    nullable_path = tmp_path / "nullable_strings.h5ad"
    str_dt = h5py.string_dtype(encoding="utf-8")

    with h5py.File(nullable_path, "w") as f:
        f.create_dataset("X", data=np.asarray(adata.X, dtype=np.float64))
        obs_grp = f.create_group("obs")
        cond_grp = obs_grp.create_group("condition")
        cond_grp.attrs["encoding-type"] = "nullable-string-array"
        cond_grp.attrs["encoding-version"] = "0.2.0"
        cond_grp.create_dataset("values", data=np.asarray(obs_cond, dtype=object), dtype=str_dt)
        cond_grp.create_dataset("mask", data=np.zeros(len(obs_cond), dtype=bool))

        var_grp = f.create_group("var")
        gene_grp = var_grp.create_group("gene_name")
        gene_grp.attrs["encoding-type"] = "nullable-string-array"
        gene_grp.attrs["encoding-version"] = "0.2.0"
        gene_grp.create_dataset("values", data=np.asarray(gene_names, dtype=object), dtype=str_dt)
        gene_grp.create_dataset("mask", data=np.zeros(len(gene_names), dtype=bool))

    loaded_nullable = load_train_only_h5ad(nullable_path, manifest)
    loaded_standard = load_train_only_h5ad(_h5ad_path, manifest)
    assert loaded_nullable.train_data_digest == loaded_standard.train_data_digest
    assert loaded_nullable.eval_gene_names == loaded_standard.eval_gene_names


def test_raw_qc_counts_positive_genes_consistently_for_csr_stored_zeros_and_dense() -> None:
    from scipy import sparse

    from alphadiana.data_preprocess.bio.profile_models.loader import (
        _apply_canonical_raw_qc_and_normalize,
    )

    n_cells = 20
    n_genes = 505
    # Each cell has 499 expressed genes (count=3 -> total 1497 >= 1000) and 1 explicit stored zero.
    rows: list[int] = []
    cols: list[int] = []
    data: list[float] = []
    for r in range(n_cells):
        for c in range(499):
            rows.append(r)
            cols.append(c)
            data.append(3.0)
        # Explicit stored zero at column 499
        rows.append(r)
        cols.append(499)
        data.append(0.0)

    x_csr = sparse.csr_matrix((data, (rows, cols)), shape=(n_cells, n_genes), dtype=np.float64)
    assert int(np.diff(x_csr.indptr)[0]) == 500  # stored entries include the explicit zero
    x_dense = x_csr.toarray()
    obs = np.asarray(["non-targeting"] * n_cells, dtype=object)

    mat_csr_500, _, kept_csr_500 = _apply_canonical_raw_qc_and_normalize(x_csr, obs, min_genes=500)
    mat_dense_500, _, kept_dense_500 = _apply_canonical_raw_qc_and_normalize(
        x_dense, obs, min_genes=500
    )
    assert kept_csr_500.size == 0
    assert kept_dense_500.size == 0
    assert mat_csr_500.shape == mat_dense_500.shape

    mat_csr_499, _, kept_csr_499 = _apply_canonical_raw_qc_and_normalize(x_csr, obs, min_genes=499)
    mat_dense_499, _, kept_dense_499 = _apply_canonical_raw_qc_and_normalize(
        x_dense, obs, min_genes=499
    )
    assert np.array_equal(kept_csr_499, kept_dense_499)
    assert kept_csr_499.size == n_cells
    assert np.allclose(mat_csr_499.toarray(), mat_dense_499, atol=1e-12)


def test_dummy_predictor_runs_end_to_end_through_submission_and_entrypoint(tmp_path: Path) -> None:
    h5ad_path, adata, manifest, gene_names = _build_synthetic_anndata(tmp_path)
    train_data = load_train_only_h5ad(h5ad_path, manifest)
    spec = _sample_spec(train_data)

    predictor = TrainMeanDummyPredictor()
    assert isinstance(predictor, ProfilePredictor)
    predictor.fit(train_data, spec)

    config = load_packaged_profile_grading_config()
    obs_cond = adata.obs["condition"].astype(str).to_numpy()
    ctrl_cells = adata.X[obs_cond == "ctrl"]
    ctrl_mean = ctrl_cells.mean(axis=0)
    assert np.allclose(train_data.ctrl_mean, ctrl_mean, atol=1e-12)

    train_mean = np.mean([train_data.train_profiles[p] for p in train_data.train_perturbation_ids], axis=0)

    def _make_bundle_and_pkg(split: str):
        pkg = build_profile_task_package(
            manifest=manifest,
            gene_names=gene_names,
            split=split,  # type: ignore[arg-type]
            de_exclude_dropouts=False,
        )
        true_profiles = {}
        de_indices = {}
        for p in pkg.evaluation_index:
            p_cells = adata.X[obs_cond == p]
            true_profiles[p] = p_cells.mean(axis=0)
            de_indices[p] = select_de_genes(
                ctrl_cells,
                p_cells,
                top_k=pkg.top_k_de,
                method="ttest",
                exclude_dropouts=False,
            ).tolist()
        bundle = build_protected_profile_bundle(
            package=pkg,
            ctrl_mean=ctrl_mean,
            train_mean=train_mean,
            true_profiles=true_profiles,
            de_indices=de_indices,
            config=config,
        )
        return pkg, bundle

    # Validation path through evaluate_profile_validation + ValidationBudget(max_calls=16).
    val_pkg, val_bundle = _make_bundle_and_pkg("val")
    val_preds = predictor.predict(val_pkg.evaluation_index)
    val_sub = ProfileSubmission.validate(
        val_preds,
        val_pkg.evaluation_index,
        gene_axis_digest=train_data.gene_axis_digest,
        expected_gene_axis_digest=val_pkg.gene_axis_digest,
        expected_n_genes=val_pkg.n_genes,
    )
    budget = ValidationBudget(limit=16)
    val_resp = evaluate_profile_validation(
        lambda req: evaluate_profile_request(val_bundle, req),
        budget,
        val_sub,
    )
    assert val_resp.aggregates["validation"] == val_resp.baselines["train_mean"]

    # CLI profile_entrypoint.main path + FinalProfileEvaluationBundle / TestOnceLedger.
    test_pkg, test_bundle = _make_bundle_and_pkg("test")
    bundle_path = tmp_path / "test.evaluator-bundle.json"
    bundle_path.write_text(json.dumps(test_bundle), encoding="utf-8")

    def _cli_runner(req: dict[str, object]) -> dict[str, object]:
        stdin_buf = io.StringIO(json.dumps(req, allow_nan=False))
        stdout_buf = io.StringIO()
        rc = entrypoint_main(bundle_path=bundle_path, stdin=stdin_buf, stdout=stdout_buf)
        assert rc == 0
        return json.loads(stdout_buf.getvalue())

    test_preds = predictor.predict(test_pkg.evaluation_index)
    test_sub = ProfileSubmission.validate(
        test_preds,
        test_pkg.evaluation_index,
        gene_axis_digest=train_data.gene_axis_digest,
        expected_gene_axis_digest=test_pkg.gene_axis_digest,
        expected_n_genes=test_pkg.n_genes,
    )
    final_eval = FinalProfileEvaluationBundle(
        runner=_cli_runner,
        ledger=TestOnceLedger(tmp_path / "ledger"),
        scope=f"{test_pkg.digest}+{spec.model_spec_digest}",
        evaluation_index=test_pkg.evaluation_index,
        gene_axis_digest=test_pkg.gene_axis_digest,
        n_genes=test_pkg.n_genes,
    )
    result = final_eval.evaluate(initial=test_sub, final=test_sub)
    assert result.final == result.baselines["train_mean"]
    assert abs(result.final.pds - 0.5) < 1e-12


def test_packaged_profile_model_specs_validate_and_match_contract() -> None:
    spec_dir = files("alphadiana.data_preprocess.bio.profile_models")
    yaml_files = [
        resource for resource in spec_dir.iterdir()
        if resource.is_file() and resource.name.endswith(".yaml")
    ]
    assert yaml_files, "No packaged Bio profile model specs"
    for resource in yaml_files:
        with as_file(resource) as spec_path:
            spec = load_profile_model_spec(spec_path)
        assert spec.evaluator_contract_digest == PROFILE_EVALUATOR_CONTRACT_DIGEST
