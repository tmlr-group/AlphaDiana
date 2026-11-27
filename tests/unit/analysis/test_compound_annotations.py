import logging
from types import SimpleNamespace

import pytest

ad = pytest.importorskip("anndata")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pcp = pytest.importorskip("pubchempy")

from alphadiana.analysis import compound_annotations  # noqa: E402 - optional dependency guards must run first


def test_lookup_requests_each_nonmissing_name_once_in_input_order(monkeypatch):
    requested = []
    record = SimpleNamespace(cid=2244, synonyms=["Aspirin"], connectivity_smiles="CC")

    def get_compounds(identifier, namespace):
        requested.append((identifier, namespace))
        return [record] if identifier == "aspirin" else []

    monkeypatch.setattr(pcp, "get_compounds", get_compounds)
    monkeypatch.setattr(compound_annotations.time, "sleep", lambda _seconds: None)
    names = ["missing", "aspirin", None, "aspirin", "", " "]
    result = compound_annotations.lookup_compounds(names)

    assert requested == [("missing", "name"), ("aspirin", "name")]
    pd.testing.assert_index_equal(result.index, pd.Index(names, name="identifier"))
    assert result["pubchem_ID"].tolist() == [pd.NA, 2244, pd.NA, 2244, pd.NA, pd.NA]


def test_annotate_compounds_preserves_existing_columns_and_observations(
    monkeypatch, caplog
):
    record = SimpleNamespace(cid=2244, synonyms=["Aspirin"], connectivity_smiles="CC")
    requested = []

    def from_cid(identifier):
        assert isinstance(identifier, int)
        requested.append(identifier)
        return record

    monkeypatch.setattr(pcp.Compound, "from_cid", from_cid)
    monkeypatch.setattr(compound_annotations.time, "sleep", lambda _seconds: None)
    obs = pd.DataFrame(
        {"compound": [2244, None, 2244.6], "smiles": ["first", "second", "third"]},
        index=["b", "a", "c"],
    )
    cells = ad.AnnData(np.zeros((3, 1)), obs=obs)

    with caplog.at_level(logging.INFO, logger=compound_annotations.__name__):
        result = compound_annotations.annotate_compounds(
            cells, query_id="compound", by="cid", copy=True
        )

    assert requested == [2244]
    assert result.obs_names.tolist() == ["b", "a", "c"]
    assert result.obs["smiles"].tolist() == ["first", "second", "third"]
    assert result.obs["pubchem_name"].iloc[0] == "Aspirin"
    assert result.obs["pubchem_ID"].tolist() == [2244, pd.NA, pd.NA]
    assert "1 not found in PubChem. Unmatched: [2244.6]" in caplog.text
    assert "pubchem_ID" not in cells.obs

    records = compound_annotations.lookup_compounds(
        ["0", "000", 0, "02244", 2244.0], by="cid"
    )
    assert requested == [2244, 2244]
    assert records["pubchem_ID"].tolist() == [pd.NA, pd.NA, pd.NA, 2244, 2244]
