"""Gene Discovery input preparation contracts."""

from __future__ import annotations

import dataclasses
import hashlib
import importlib
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.data_preprocess.bio import GeneDiscoveryInputs

prepare_module = importlib.import_module(
    "alphadiana.data_preprocess.bio.prepare_gene_discovery"
)
state_mapping = importlib.import_module("alphadiana.data_preprocess.bio.state_mapping")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _nullable_string_writes(anndata, enabled: bool):
    settings = getattr(anndata, "settings", None)
    if hasattr(settings, "allow_write_nullable_strings"):
        return settings.override(allow_write_nullable_strings=enabled)
    return nullcontext()


def test_state_basal_write_preserves_nullable_strings_in_legacy_encoding(
    tmp_path: Path,
) -> None:
    ad = pytest.importorskip("anndata")
    h5py = pytest.importorskip("h5py")
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    basal = ad.AnnData(
        X=np.array([[1, 2], [3, 4]]),
        obs=pd.DataFrame(
            {
                "cell_barcode": pd.array(["retained", None], dtype="string"),
                "absent_barcode": pd.array([None, None], dtype="string"),
                "gem_group": pd.Categorical(
                    pd.array(["1", "2"], dtype="string"), ordered=True
                ),
            },
            index=pd.Index(["cell-1", "cell-2"], dtype="string"),
        ),
        var=pd.DataFrame(index=pd.Index(["feature-1", "feature-2"], dtype="string")),
    )
    path = tmp_path / "basal.h5ad"

    with _nullable_string_writes(ad, False):
        prepare_module._write_state_basal(basal, path)

    with h5py.File(path) as stored:
        for axis in ("obs", "var"):
            assert stored[axis]["_index"].attrs["encoding-type"] == "string-array"
        for column in ("cell_barcode", "absent_barcode", "gem_group"):
            field = stored["obs"][column]
            assert field.attrs["encoding-type"] == "categorical"
            assert field["categories"].attrs["encoding-type"] == "string-array"
    restored = ad.read_h5ad(path)
    assert list(restored.obs_names) == ["cell-1", "cell-2"]
    assert list(restored.var_names) == ["feature-1", "feature-2"]
    assert restored.obs["cell_barcode"].iloc[0] == "retained"
    assert restored.obs["cell_barcode"].isna().tolist() == [False, True]
    assert restored.obs["absent_barcode"].isna().all()
    assert restored.obs["gem_group"].cat.ordered
    assert list(restored.obs["gem_group"]) == ["1", "2"]
    np.testing.assert_array_equal(restored.X, [[1, 2], [3, 4]])


@pytest.mark.parametrize(
    "with_released_prediction,inference_only",
    [(True, False), (False, False), (False, True)],
)
def test_candidates_come_from_the_inference_axis_not_released_predictions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    with_released_prediction: bool,
    inference_only: bool,
) -> None:
    ad = pytest.importorskip("anndata")
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    model_dir = tmp_path / "model"
    evaluation_dir = model_dir / "eval_best.ckpt"
    checkpoint = model_dir / "checkpoints" / "best.ckpt"
    evaluation_dir.mkdir(parents=True)
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_bytes(b"checkpoint")
    checkpoint_sha256 = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    prediction = evaluation_dir / "adata_pred.h5ad"
    with _nullable_string_writes(ad, True):
        if with_released_prediction:
            ad.AnnData(X=np.zeros((1, 2)), obs={"gene": ["A"]}).write_h5ad(prediction)
        ad.AnnData(
            X=np.zeros((8, 2)),
            obs={
                "gene": ["non-targeting"] * 8,
                "cell_line": ["k562"] * 8,
                "gem_group": ["1"] * 8,
            },
        ).write_h5ad(evaluation_dir / "adata_real.h5ad")
    parquet = split = None
    if inference_only:
        split = tmp_path / "split_manifest.json"
        split.write_text(
            json.dumps(
                {
                    "dataset_id": prepare_module.DATASET_ID,
                    "unit_id": f"{prepare_module.DATASET_ID}-seed3",
                    "seed": 3,
                    "evidence_source": "official",
                    "generator_revision": "fixture",
                    "environment_digest": "sha256:" + "e" * 64,
                    "members": [
                        {"perturbation": "A", "split": "val"},
                        {"perturbation": "B", "split": "val"},
                        {"perturbation": "T", "split": "train"},
                        {"perturbation": "U", "split": "test"},
                    ],
                }
            ),
            encoding="utf-8",
        )

        def forbid_parquet(*args, **kwargs):
            pytest.fail("split-manifest preparation opened a Parquet file")

        monkeypatch.setattr(pd, "read_parquet", forbid_parquet)
    else:
        parquet = tmp_path / "replogle_k562_essential_full-h.all-all.pq"
        pd.DataFrame(
            {
                "pert": ["A", "B"],
                "pheno": [prepare_module.PHENOTYPE] * 2,
                "mean_diff": [0.1, 1.0],
                "split-3": ["val", "val"],
            }
        ).to_parquet(parquet)
    binding = SimpleNamespace(
        checkpoint_sha256=checkpoint_sha256,
        model_spec=SimpleNamespace(cell_context="k562"),
    )
    monkeypatch.setattr(prepare_module, "load_state_model_binding", lambda _: binding)
    monkeypatch.setattr(
        prepare_module,
        "load_state_public_mapping",
        lambda _: SimpleNamespace(
            perturbation_axis=("A", "B", "non-targeting"), gene_axis=("G1", "G2")
        ),
    )
    monkeypatch.setattr(
        prepare_module,
        "load_state_release_pins",
        lambda _: SimpleNamespace(
            adata_real_sha256=_sha256(evaluation_dir / "adata_real.h5ad"),
            adata_pred_sha256=_sha256(prediction)
            if with_released_prediction
            else "0" * 64,
        ),
    )

    paths = GeneDiscoveryInputs(
        state_model_dir=model_dir,
        state_model_binding=tmp_path / "binding.yaml",
        dataset_id="replogle_k562_essential_full",
        perturbhd_parquet=parquet,
        split_manifest=split,
        run_dir=tmp_path / "run",
        cells_per_perturbation=2,
    )
    if not with_released_prediction and not inference_only:
        with pytest.raises(FileNotFoundError, match=r"adata_pred\.h5ad"):
            prepare_module.prepare_gene_discovery_inputs(
                paths, reuse_state_output=False
            )
    prepared = prepare_module.prepare_gene_discovery_inputs(
        paths,
        reuse_state_output=False,
        require_released_prediction=with_released_prediction or inference_only,
    )

    assert prepared.candidates == ("A", "B")
    if inference_only:
        assert prepared.labels is None
        assert prepared.perturbhd_parquet is None
        assert prepared.split_manifest_digest.startswith("sha256:")
        with pytest.raises(ValueError, match="require the PerturbHD benchmark Parquet"):
            prepare_module.load_gene_discovery_evidence(prepared)
    else:
        assert prepared.labels == {"A": False, "B": True}
    assert prepared.released_prediction == prediction
    assert prepared.gene_axis == ("G1", "G2")
    assert prepared.released_prediction_sha256 == (
        _sha256(prediction) if with_released_prediction and not inference_only else None
    )
    assert ad.read_h5ad(prepared.basal_path).n_obs == paths.cells_per_perturbation


def _release_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, pred_pin, real_pin
):
    ad = pytest.importorskip("anndata")
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    model_dir = tmp_path / "model"
    evaluation_dir = model_dir / "eval_best.ckpt"
    checkpoint = model_dir / "checkpoints" / "best.ckpt"
    evaluation_dir.mkdir(parents=True)
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_bytes(b"checkpoint")
    obs = {
        "gene": ["non-targeting"] * 4,
        "cell_line": ["k562"] * 4,
        "gem_group": ["1"] * 4,
    }
    with _nullable_string_writes(ad, True):
        ad.AnnData(X=np.zeros((4, 2)), obs={"gene": ["A"] * 4}).write_h5ad(
            evaluation_dir / "adata_pred.h5ad"
        )
        ad.AnnData(X=np.ones((4, 2)), obs=obs).write_h5ad(
            evaluation_dir / "adata_real.h5ad"
        )
    parquet = tmp_path / "replogle_k562_essential_full-h.all-all.pq"
    pd.DataFrame(
        {
            "pert": ["A", "B"],
            "pheno": [prepare_module.PHENOTYPE] * 2,
            "mean_diff": [0.1, 1.0],
            "split-3": ["val", "val"],
        }
    ).to_parquet(parquet)
    binding = SimpleNamespace(
        checkpoint_sha256=_sha256(checkpoint),
        model_spec=SimpleNamespace(cell_context="k562"),
    )
    monkeypatch.setattr(prepare_module, "load_state_model_binding", lambda _: binding)
    monkeypatch.setattr(
        prepare_module,
        "load_state_public_mapping",
        lambda _: SimpleNamespace(
            perturbation_axis=("A", "B", "non-targeting"), gene_axis=("G1", "G2")
        ),
    )
    pins = SimpleNamespace(
        adata_pred_sha256=pred_pin or _sha256(evaluation_dir / "adata_pred.h5ad"),
        adata_real_sha256=real_pin or _sha256(evaluation_dir / "adata_real.h5ad"),
    )
    monkeypatch.setattr(prepare_module, "load_state_release_pins", lambda _: pins)
    return GeneDiscoveryInputs(
        state_model_dir=model_dir,
        state_model_binding=tmp_path / "binding.yaml",
        perturbhd_parquet=parquet,
        run_dir=tmp_path / "run",
        cells_per_perturbation=2,
    )


def test_release_files_must_match_their_reviewed_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _release_fixture(
        tmp_path / "real", monkeypatch, pred_pin=None, real_pin="0" * 64
    )
    for require_prediction in (True, False):
        with pytest.raises(ValueError, match=r"adata_real\.h5ad does not match"):
            prepare_module.prepare_gene_discovery_inputs(
                paths, require_released_prediction=require_prediction
            )

    paths = _release_fixture(
        tmp_path / "pred", monkeypatch, pred_pin="0" * 64, real_pin=None
    )
    with pytest.raises(ValueError, match=r"adata_pred\.h5ad does not match"):
        prepare_module.prepare_gene_discovery_inputs(paths)
    # Without calibration the released prediction is neither read nor trusted.
    prepared = prepare_module.prepare_gene_discovery_inputs(
        paths, require_released_prediction=False
    )
    assert prepared.released_prediction_sha256 is None
    with pytest.raises(ValueError, match="pinned released prediction"):
        prepare_module.load_gene_discovery_evidence(prepared)


def test_release_pins_fail_closed_for_unpinned_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _release_fixture(tmp_path, monkeypatch, pred_pin=None, real_pin=None)
    binding = prepare_module.load_state_model_binding(paths.state_model_binding)
    # The real packaged loader: the fixture checkpoint is not a reviewed release.
    monkeypatch.setattr(
        prepare_module, "load_state_release_pins", state_mapping.load_state_release_pins
    )
    binding.model_spec.id = "state-fewshot-k562"
    binding.model_spec.checkpoint_sha256 = binding.checkpoint_sha256
    with pytest.raises(ValueError, match="no reviewed STATE release pins"):
        prepare_module.prepare_gene_discovery_inputs(paths)


@pytest.mark.parametrize("release_axis", [("0", "1"), ("G1", "G2")])
def test_live_output_is_checked_against_the_bound_gene_axis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, release_axis: tuple[str, str]
) -> None:
    ad = pytest.importorskip("anndata")
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    released = tmp_path / "adata_pred.h5ad"
    labels = ["non-targeting", "T1", "T2", "T3", "T4"]
    release_x = np.asarray([[0, 0], [1, 0], [0, 1], [2, 1], [-2, 1]], dtype=float)
    matrix = ad.AnnData(release_x, obs={"gene": labels})
    matrix.var_names = list(release_axis)
    matrix.write_h5ad(released)
    parquet = tmp_path / "benchmark.pq"
    pd.DataFrame(
        {
            "pert": ["T1", "T2", "T3", "T4", "A", "B"],
            "pheno": [prepare_module.PHENOTYPE] * 6,
            "mean_diff": [1.0, -1.0, 1.0, -3.0, 0.0, 0.0],
            "split-3": ["train"] * 4 + ["val"] * 2,
        }
    ).to_parquet(parquet)
    live = tmp_path / "state-predicted.h5ad"
    live_matrix = ad.AnnData(
        np.asarray([[0, 0], [1, 0], [0, 1]], dtype=float),
        obs={"gene": ["non-targeting", "A", "B"]},
    )
    live_matrix.var_names = ["G1", "G2"]
    live_matrix.write_h5ad(live)
    monkeypatch.setattr(
        prepare_module,
        "load_state_inference_receipt",
        lambda *args, **kwargs: SimpleNamespace(
            image_reference="image",
            image_digest="sha256:" + "1" * 64,
            output_sha256="2" * 64,
        ),
    )
    prepared = prepare_module.PreparedGeneDiscoveryInputs(
        candidates=("A", "B"),
        labels={"A": False, "B": True},
        checkpoint=tmp_path / "best.ckpt",
        checkpoint_sha256="3" * 64,
        released_prediction=released,
        perturbhd_parquet=parquet,
        basal_path=tmp_path / "basal.h5ad",
        candidate_tsv=tmp_path / "candidates.tsv",
        state_output=live,
        gene_axis=("G1", "G2"),
        released_prediction_sha256=_sha256(released),
    )

    evidence = prepare_module.load_gene_discovery_evidence(prepared)

    from alphadiana.data_preprocess.bio.target_scoring import fit_train_mapping

    named = tmp_path / "named.h5ad"
    matrix.var_names = ["G1", "G2"]
    matrix.write_h5ad(named)
    reference, _, _ = fit_train_mapping(
        named,
        pd.read_parquet(parquet),
        phenotype=prepare_module.PHENOTYPE,
        split_column="split-3",
        control="non-targeting",
        alphas=np.logspace(-2, 5, 16),
    )
    expected = reference.predict(
        pd.DataFrame([[1.0, 0.0], [0.0, 1.0]], columns=["G1", "G2"])
    )
    np.testing.assert_allclose(
        [evidence.effects["A"], evidence.effects["B"]], expected, atol=1e-12
    )
    assert evidence.train_count == 4

    # The released prediction is re-hashed when calibration reads it.
    with pytest.raises(ValueError, match="does not match its reviewed pin"):
        prepare_module.load_gene_discovery_evidence(
            dataclasses.replace(prepared, released_prediction_sha256="4" * 64)
        )

    live_matrix.var_names = ["0", "1"]
    live_matrix.write_h5ad(live)
    with pytest.raises(ValueError, match="bound STATE gene axis"):
        prepare_module.load_gene_discovery_evidence(prepared)
    with pytest.raises(ValueError, match="training gene axis"):
        prepare_module.load_gene_discovery_evidence(
            dataclasses.replace(prepared, gene_axis=("G1", "G2", "G3"))
        )


def test_calibration_rechecks_release_after_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ad = pytest.importorskip("anndata")
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    paths = _release_fixture(tmp_path, monkeypatch, pred_pin=None, real_pin=None)
    released = paths.state_model_dir / "eval_best.ckpt" / "adata_pred.h5ad"
    matrix = ad.AnnData(
        np.asarray([[0, 0], [1, 0], [0, 1], [2, 1], [-2, 1]], dtype=float),
        obs={"gene": ["non-targeting", "T1", "T2", "T3", "T4"]},
    )
    matrix.var_names = ["0", "1"]
    matrix.write_h5ad(released)
    pd.DataFrame(
        {
            "pert": ["T1", "T2", "T3", "T4", "A", "B"],
            "pheno": [prepare_module.PHENOTYPE] * 6,
            "mean_diff": [1.0, -1.0, 1.0, -3.0, 0.0, 0.0],
            "split-3": ["train"] * 4 + ["val"] * 2,
        }
    ).to_parquet(paths.perturbhd_parquet)
    pins = SimpleNamespace(
        adata_pred_sha256=_sha256(released),
        adata_real_sha256=_sha256(released.with_name("adata_real.h5ad")),
    )
    monkeypatch.setattr(prepare_module, "load_state_release_pins", lambda _: pins)
    prepared = prepare_module.prepare_gene_discovery_inputs(paths)
    assert prepared.released_prediction_sha256 == pins.adata_pred_sha256
    live = ad.AnnData(
        np.asarray([[0, 0], [1, 0], [0, 1]], dtype=float),
        obs={"gene": ["non-targeting", "A", "B"]},
    )
    live.var_names = ["G1", "G2"]
    live.write_h5ad(prepared.state_output)
    monkeypatch.setattr(
        prepare_module,
        "load_state_inference_receipt",
        lambda *args, **kwargs: SimpleNamespace(
            image_reference="image",
            image_digest="sha256:" + "1" * 64,
            output_sha256="2" * 64,
        ),
    )
    # Real preparation and calibration succeed before a long-running inference gap.
    evidence = prepare_module.load_gene_discovery_evidence(prepared)
    assert evidence.train_count == 4
    assert set(evidence.effects) == {"A", "B"}
    matrix.X *= 3.0
    matrix.write_h5ad(released)
    assert _sha256(released) != prepared.released_prediction_sha256
    with pytest.raises(ValueError, match=r"adata_pred\.h5ad does not match"):
        prepare_module.load_gene_discovery_evidence(prepared)
