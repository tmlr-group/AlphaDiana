import numpy as np
import pytest

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("scanpy")
pytest.importorskip("ott")

from alphadiana.analysis.cinemaot import Cinemaot  # noqa: E402 - optional dependency guards must run first


def test_cinemaot_matching_and_effect_preserve_observed_cell_axes():
    rng = np.random.default_rng(102)
    counts = rng.normal(size=(60, 5))
    group = np.tile(["control", "treated"], 30)
    cells = ad.AnnData(
        counts,
        obs=pd.DataFrame({"condition": group}, index=[f"cell-{i}" for i in range(60)]),
    )

    model = Cinemaot()
    result = model.causaleffect(
        cells,
        pert_key="condition",
        control="control",
        use_rep="X",
        dim=5,
        thres=1.0,
        smoothness=0.1,
        return_matching=True,
    )

    assert result.obs_names.tolist() == cells.obs_names[group == "treated"].tolist()
    assert result.var_names.tolist() == cells.var_names.tolist()
    assert cells.obsm["cf"].shape == (60, 5)
    assert result.obsm["ot"].flags.writeable
    assert result.obsm["X_embedding"].flags.writeable
    transport = result.obsm["ot"].astype(float)
    np.testing.assert_allclose(
        result.X,
        counts[group == "treated"]
        - (transport / transport.sum(axis=1, keepdims=True))
        @ counts[group == "control"],
    )
    with pytest.raises(ValueError, match="requires observed control and treatment"):
        model.causaleffect(
            cells, pert_key="condition", control="missing", use_rep="X", dim=5
        )

    with pytest.raises(ValueError, match="requires.*raw"):
        model.generate_pseudobulk(
            cells, result, pert_key="condition", control="control"
        )
    assert "leiden" not in result.obs
    assert not result.obsp

    cells.raw = ad.AnnData(sparse.csr_matrix(counts), obs=cells.obs.copy())
    for expected, actual in zip(
        model.attribution_scatter(cells, "condition", "control"),
        model.attribution_scatter(cells, "condition", "control", use_raw=True),
        strict=True,
    ):
        np.testing.assert_array_equal(expected, actual)

    cells.obs["stratum"] = group
    with pytest.raises(ValueError, match="No preweighting strata are shared"):
        model.causaleffect(
            cells,
            pert_key="condition",
            control="control",
            use_rep="X",
            dim=5,
            thres=1.0,
            preweight_label="stratum",
        )
