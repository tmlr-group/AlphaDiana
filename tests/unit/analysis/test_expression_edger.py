from concurrent.futures import ThreadPoolExecutor

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("formulaic_contrasts")
try:
    packages = pytest.importorskip("rpy2.robjects.packages")
except (OSError, ValueError) as error:
    pytest.skip(f"R runtime unavailable: {error}", allow_module_level=True)
if not packages.isinstalled("edgeR"):
    pytest.skip("The edgeR R package is not installed", allow_module_level=True)
from scipy.sparse import csr_matrix  # noqa: E402 - optional dependency guards must run first

from alphadiana.analysis.expression_edger import fit_edger_expression  # noqa: E402 - optional dependency guards must run first


def test_edger_keeps_two_fits_independent():
    rng = np.random.default_rng(499)
    group = np.repeat(["a", "b"], 8)
    obs = pd.DataFrame(
        {"group": group}, index=[f"sample{i}" for i in range(len(group))]
    )
    counts = rng.negative_binomial(5, 0.3, size=(len(group), 49))
    counts[group == "b", :6] *= 3
    data = ad.AnnData(np.sqrt(counts), obs=obs)
    data.layers["counts"] = csr_matrix(counts)
    data.var["keep"] = np.arange(data.n_vars) != 5
    fit = fit_edger_expression(data, design="~group", layer="counts", mask="keep")
    contrast = fit.cond(group="b") - fit.cond(group="a")
    result = fit.test_contrasts({"b": contrast})
    independent = ad.AnnData(rng.negative_binomial(9, 0.4, size=data.shape), obs=obs)
    other = fit_edger_expression(independent, design="~group")
    assert len(other.test_contrasts(contrast)) == data.n_vars
    pd.testing.assert_frame_equal(
        result, fit.test_contrasts({"b": contrast}), check_exact=True
    )
    assert result.columns.tolist() == [
        "variable",
        "log_fc",
        "logCPM",
        "F",
        "p_value",
        "adj_p_value",
        "contrast",
    ]
    assert len(result) == data.n_vars - 1
    assert result["p_value"].is_monotonic_increasing
    assert data.layers["counts"].format == "csr"

    with ThreadPoolExecutor(max_workers=1) as executor:
        threaded_fit = executor.submit(
            fit_edger_expression,
            data,
            design="~group",
            layer="counts",
            mask="keep",
        ).result()
        threaded = executor.submit(
            threaded_fit.test_contrasts, {"b": contrast}
        ).result()
    pd.testing.assert_frame_equal(result, threaded, check_exact=True)


def test_edger_follows_near_integer_and_sparse_count_validation():
    rng = np.random.default_rng(84)
    counts = rng.negative_binomial(8, 0.32, (16, 25)) + 1
    obs = pd.DataFrame(
        {"group": ["a"] * 8 + ["b"] * 8}, index=[str(i) for i in range(16)]
    )
    near_integer = ad.AnnData(counts + 5e-7, obs=obs)
    fit = fit_edger_expression(near_integer, design="~group")
    assert len(fit.test_contrasts(np.array([0, 1]))) == counts.shape[1]

    col = np.tile(np.arange(counts.shape[1]), counts.shape[0])
    values = counts.ravel().copy()
    values[0] += 2
    indptr = np.arange(0, counts.size + 1, counts.shape[1])
    indptr[1:] += 1
    duplicate = csr_matrix(
        (np.insert(values, 0, -2), np.insert(col, 0, 0), indptr),
        shape=counts.shape,
    )
    sparse_fit = fit_edger_expression(ad.AnnData(duplicate, obs=obs), design="~group")
    dense_fit = fit_edger_expression(ad.AnnData(counts, obs=obs), design="~group")
    pd.testing.assert_frame_equal(
        dense_fit.test_contrasts(np.array([0, 1])),
        sparse_fit.test_contrasts(np.array([0, 1])),
        check_exact=True,
    )
    near_integer.X[0, 0] += 3e-6
    with pytest.raises(ValueError, match="integer expression counts"):
        fit_edger_expression(near_integer, design="~group")
