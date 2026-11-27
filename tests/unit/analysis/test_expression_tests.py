import warnings

import numpy as np
import pandas as pd
import pytest

ad = pytest.importorskip("anndata")
pytest.importorskip("scipy", minversion="1.15")
sparse = pytest.importorskip("scipy.sparse")
stats = pytest.importorskip("scipy.stats")
multitest = pytest.importorskip("statsmodels.stats.multitest")
pytest.importorskip("numba")
pytest.importorskip("joblib")

from alphadiana.analysis.expression_tests import (  # noqa: E402 - optional dependency guards must run first
    compare_expression_groups as compare_expression,
)


def test_paired_tests_align_shuffled_rows_by_id_and_use_selected_layer():
    baseline = np.array([4, 20, 1, 6, 7, 12], dtype=float)
    treated = baseline + np.array([1, 3, 2, -1, 4, 2])
    obs = pd.DataFrame(
        {
            "condition": ["control"] * len(baseline) + ["treated"] * len(treated),
            "donor": pd.Categorical(list("abcdef") * 2, categories=list("cebfad")),
        },
        index=[str(j) for j in range(2 * len(baseline))],
    )
    data = ad.AnnData(np.zeros((len(obs), 2)), obs=obs)
    data.layers["counts"] = sparse.csr_matrix(
        np.column_stack([np.r_[baseline, treated], np.ones(len(obs))])
    )
    data.var["keep"] = [True, False]
    data = data[[6, 4, 0, 9, 8, 11, 5, 1, 7, 2, 10, 3]].copy()
    options = {"alternative": "less"}
    for method, reference in (
        ("t_test", stats.ttest_rel),
        ("wilcoxon", stats.wilcoxon),
    ):
        expected = reference(baseline, treated, **options)
        actual = compare_expression(
            data,
            method=method,
            column="condition",
            baseline="control",
            groups_to_compare="treated",
            paired_by="donor",
            mask="keep",
            layer="counts",
            test_kwargs=options,
        ).iloc[0]
        assert actual["variable"] == "0"
        assert actual["statistic"] == pytest.approx(expected.statistic)
        assert actual["p_value"] == pytest.approx(expected.pvalue)
        assert actual["log_fc"] == pytest.approx(
            np.log2(treated.mean()) - np.log2(baseline.mean())
        )


@pytest.mark.parametrize("pair_ids", [[1, 1, 2, 2], [1, 2, 1, 3], [1, 2, 1, None]])
def test_incomplete_or_ambiguous_pairs_raise(pair_ids):
    obs = pd.DataFrame(
        {"condition": ["A", "A", "B", "B"], "donor": pair_ids}, index=list("abcd")
    )
    data = ad.AnnData(np.arange(4, dtype=float)[:, None], obs=obs)
    with pytest.raises(ValueError, match="Pairing requires"):
        compare_expression(
            data, method="t_test", column="condition", baseline="A", paired_by="donor"
        )


@pytest.mark.parametrize("as_sparse", [False, True])
def test_global_fdr_and_all_equal_columns(as_sparse):
    rng = np.random.default_rng(2026)
    groups = ["B", "A", "C"]
    values = np.column_stack(
        [
            rng.integers(0, 5, 30) + np.repeat([3, 1, 2], 10),
            rng.integers(0, 4, 30),
            np.ones(30),
            np.zeros(30),
            np.repeat([3, 1, 2], 10),
        ]
    )
    obs = pd.DataFrame(
        {"condition": np.repeat(groups, 10)}, index=[str(j) for j in range(30)]
    )
    data = ad.AnnData(sparse.csr_matrix(values) if as_sparse else values, obs=obs)
    for method in ("t_test", "wilcoxon"):
        table = compare_expression(
            data,
            method=method,
            column="condition",
            baseline="A",
            groups_to_compare=["C", "B"],
        )
        assert list(table) == [
            "variable",
            "log_fc",
            "p_value",
            "statistic",
            "comparison",
            "adj_p_value",
        ]
        assert list(table["comparison"].unique()) == ["C_vs_A", "B_vs_A"]
        assert table.loc[table["variable"].isin(["2", "3"]), "p_value"].isna().all()
        assert table.loc[table["variable"].isin(["2", "3"]), "adj_p_value"].isna().all()
        assert table.loc[table["variable"] == "3", "log_fc"].isna().all()
        valid = table.loc[table["p_value"].notna()]
        np.testing.assert_array_equal(
            valid["adj_p_value"], multitest.fdrcorrection(valid["p_value"])[1]
        )
        within_group = valid.groupby("comparison")["p_value"].transform(
            lambda p: multitest.fdrcorrection(p)[1]
        )
        assert not np.allclose(valid["adj_p_value"], within_group)


def test_signed_rank_and_mann_whitney_all_equal_follow_the_selected_path():
    obs = pd.DataFrame(
        {"condition": ["A"] * 5 + ["B"] * 5, "donor": list("abcde") * 2},
        index=[str(j) for j in range(10)],
    )
    data = ad.AnnData(np.ones((10, 1)), obs=obs)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        expected = stats.wilcoxon(np.ones((5, 1)), np.ones((5, 1)), axis=0)
        paired = compare_expression(
            data, method="wilcoxon", column="condition", baseline="A", paired_by="donor"
        )
    np.testing.assert_equal(paired["p_value"].to_numpy(), expected.pvalue)
    unpaired = compare_expression(
        data, method="wilcoxon", column="condition", baseline="A"
    )
    expected_unpaired = stats.mannwhitneyu(np.ones((5, 1)), np.ones((5, 1)), axis=0)
    np.testing.assert_equal(unpaired["p_value"].to_numpy(), expected_unpaired.pvalue)


@pytest.mark.parametrize("paired", [False, True])
def test_seeded_permutation_matches_one_scipy_stream_per_masked_variable(paired):
    rng = np.random.default_rng(7)
    values = rng.integers(0, 7, (18, 4)).astype(np.float32)
    values[:, 0] = 0
    obs = pd.DataFrame(
        {"condition": ["A"] * 9 + ["B"] * 9, "donor": list(range(9)) * 2},
        index=[str(j) for j in range(18)],
    )
    data = ad.AnnData(sparse.csr_matrix(values), obs=obs)
    data.var["use"] = [True, True, False, True]
    pair_order = np.array([8, 0, 2, 3, 4, 1, 6, 5, 7])
    data.obs["donor"] = pd.Categorical(data.obs["donor"], categories=pair_order)
    if paired:
        data = data[rng.permutation(len(data))].copy()
    else:
        pair_order = np.arange(9)

    def mean_diff(baseline, comparison, axis=-1):
        return comparison.mean(axis=axis) - baseline.mean(axis=axis)

    options = {
        "method": "permutation",
        "column": "condition",
        "baseline": "A",
        "paired_by": "donor" if paired else None,
        "mask": "use",
        "n_permutations": 31,
        "test_statistic": mean_diff,
        "test_kwargs": {"rng": 23, "alternative": "less"},
    }
    result = compare_expression(data, **options).set_index("variable")
    for j, child in zip([0, 1, 3], np.random.default_rng(23).spawn(3), strict=True):
        expected = stats.permutation_test(
            [values[pair_order, j], values[9 + pair_order, j]],
            mean_diff,
            n_resamples=31,
            rng=child,
            alternative="less",
            permutation_type="samples" if paired else "independent",
        )
        assert result.loc[str(j), "p_value"] == expected.pvalue
        assert result.loc[str(j), "statistic"] == expected.statistic
    assert np.isnan(result.loc["0", "log_fc"])


def test_missing_pair_id_raises_even_when_the_other_pairs_are_complete():
    obs = pd.DataFrame(
        {"condition": ["A", "A", "B", "B", "A"], "donor": [1, 2, 1, 2, None]},
        index=list("abcde"),
    )
    data = ad.AnnData(np.ones((5, 1)), obs=obs)
    with pytest.raises(ValueError, match="Pairing requires"):
        compare_expression(
            data, method="t_test", column="condition", baseline="A", paired_by="donor"
        )


def test_absent_comparison_group_raises():
    obs = pd.DataFrame({"condition": ["A", "A"]}, index=["a", "b"])
    data = ad.AnnData(np.ones((2, 1)), obs=obs)
    with pytest.raises(ValueError, match="no observations for group 'missing'"):
        compare_expression(
            data,
            method="t_test",
            column="condition",
            baseline="A",
            groups_to_compare="missing",
        )
