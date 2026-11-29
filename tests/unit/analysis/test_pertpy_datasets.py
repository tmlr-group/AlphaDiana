import gzip
from zipfile import ZipFile

import pytest

ad = pytest.importorskip("anndata")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pooch = pytest.importorskip("pooch")

from alphadiana.analysis import pertpy_datasets  # noqa: E402 - optional dependency guards must run first


def test_zip_loader_reads_the_named_member(tmp_path, monkeypatch):
    data = ad.AnnData(np.array([[1.0, 2.0]]))
    source = tmp_path / "reference.h5ad"
    data.write_h5ad(source)
    path = tmp_path / "reference.h5ad.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("../unrelated.h5ad", b"unrelated file")
        archive.write(source, arcname=source.name)
    monkeypatch.setitem(
        pertpy_datasets._ASSETS, "zip_test", (path.name, pooch.file_hash(path))
    )

    actual = pertpy_datasets.load_pertpy_dataset("zip_test", path=path)

    np.testing.assert_array_equal(actual.X, data.X)
    assert not (tmp_path.parent / "unrelated.h5ad").exists()


def test_local_copy_and_verified_cache_read_the_same_anndata(tmp_path, monkeypatch):
    data = ad.AnnData(
        np.array([[1.0, 0.0], [0.0, 2.0]]),
        obs=pd.DataFrame({"sample": ["a", "b"]}, index=["cell2", "cell1"]),
        var=pd.DataFrame(index=["gene2", "gene1"]),
        layers={"counts": np.array([[1, 0], [0, 2]])},
    )
    data.uns["reference"] = "example"
    path = tmp_path / "data.h5ad"
    data.write_h5ad(path)
    monkeypatch.setitem(
        pertpy_datasets._ASSETS, "test", (path.name, pooch.file_hash(path))
    )

    for options in ({"path": path}, {"cache_dir": tmp_path}):
        actual = pertpy_datasets.load_pertpy_dataset("test", **options)
        pd.testing.assert_frame_equal(actual.obs, data.obs, check_exact=True)
        pd.testing.assert_frame_equal(actual.var, data.var, check_exact=True)
        np.testing.assert_array_equal(actual.X, data.X)
        np.testing.assert_array_equal(actual.layers["counts"], data.layers["counts"])
        assert actual.uns == data.uns

    with path.open("ab") as stream:
        stream.write(b"changed content")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        pertpy_datasets.load_pertpy_dataset("test", path=path)
    with pytest.raises(ValueError, match="local path or a cache directory"):
        pertpy_datasets.load_pertpy_dataset("test", path=path, cache_dir=tmp_path)


def test_multimodal_loader_populates_global_metadata(tmp_path, monkeypatch):
    md = pytest.importorskip("mudata")
    rna = ad.AnnData(
        np.ones((2, 1)), obs=pd.DataFrame({"sample": [0, 1]}, index=["b", "a"])
    )
    protein = rna.copy()
    protein.var_names = ["protein"]
    data = md.MuData({"rna": rna, "adt": protein})
    path = tmp_path / "data.h5mu"
    data.write_h5mu(path)
    monkeypatch.setitem(
        pertpy_datasets._ASSETS, "test", (path.name, pooch.file_hash(path))
    )
    loaded = pertpy_datasets.load_pertpy_dataset("test", path=path)
    assert list(loaded.mod) == ["rna", "adt"]
    assert loaded.obs_names.tolist() == ["b", "a"]
    assert loaded.obs["rna:sample"].tolist() == [0, 1]


def test_bulk_soft_file_uses_scanpy_reader(tmp_path, monkeypatch):
    pytest.importorskip("scanpy")
    path = tmp_path / "data.soft.gz"
    with gzip.open(path, "wt") as stream:
        stream.write(
            "!subset_description = untreated\n"
            "!subset_sample_id = GSM1\n"
            "!dataset_table_begin\n"
            "ID_REF\tIDENTIFIER\tGSM1\n"
            "ref1\tg1\t1.5\n"
            "!dataset_table_end\n"
        )
    monkeypatch.setitem(
        pertpy_datasets._ASSETS, "test", (path.name, pooch.file_hash(path))
    )
    actual = pertpy_datasets.load_pertpy_dataset("test", path=path)
    assert actual.obs_names.tolist() == ["GSM1"]
    assert actual.var_names.tolist() == ["g1"]
    assert actual.obs["groups"].tolist() == ["untreated"]
    np.testing.assert_array_equal(actual.X, [[1.5]])
