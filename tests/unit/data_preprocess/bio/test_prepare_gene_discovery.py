"""Gene Discovery input preparation contracts."""

from __future__ import annotations

import hashlib
import importlib
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.data_preprocess.bio import GeneDiscoveryInputs

prepare_module = importlib.import_module("alphadiana.data_preprocess.bio.prepare_gene_discovery")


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
    "with_released_prediction,inference_only", [(True, False), (False, False), (False, True)]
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
        lambda _: SimpleNamespace(perturbation_axis=("A", "B", "non-targeting")),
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
            prepare_module.prepare_gene_discovery_inputs(paths, reuse_state_output=False)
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
    assert ad.read_h5ad(prepared.basal_path).n_obs == paths.cells_per_perturbation
