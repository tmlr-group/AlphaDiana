"""Paired and unpaired differential expression on sample-level profiles."""

from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from numba import njit, prange
from scipy import special, stats
from scipy.sparse import csc_array, issparse
from statsmodels.stats.multitest import fdrcorrection

if TYPE_CHECKING:
    from anndata import AnnData

ExpressionTest = Literal["t_test", "wilcoxon", "permutation"]
TestStatistic = Callable[..., float | np.ndarray]
_MAX_BLOCK_ELEMENTS = 8_000_000


# Column moments and ranks adapted from pertpy (MIT, third_party/pertpy-LICENSE.txt),
# revision 9829c1a284c7bd2e9e5706fd4a743f46f45fb875.
def _csc_columns(x) -> tuple[np.ndarray, np.ndarray]:
    """Column pointers and stored values of `x` in CSC format, as int64 and float64."""
    x = csc_array(x)
    return x.indptr.astype(np.int64, copy=False), x.data.astype(np.float64, copy=False)


@njit(parallel=True, cache=True)
def _column_sums(indptr: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Sum of the stored values of every column of a CSC matrix, with compensated summation since columns are long."""
    sums = np.empty(len(indptr) - 1)
    for j in prange(len(sums)):
        total = compensation = 0.0
        for value in values[indptr[j] : indptr[j + 1]]:
            updated = total + value
            compensation += (
                (total - updated) + value
                if abs(total) >= abs(value)
                else (value - updated) + total
            )
            total = updated
        sums[j] = total + compensation
    return sums


def _column_means(x) -> np.ndarray:
    """Mean of every column in float64, from the stored entries if `x` is sparse."""
    n = x.shape[0]
    if n == 0:
        return np.full(x.shape[1], np.nan)
    if not issparse(x):
        return np.asarray(x).mean(axis=0, dtype=np.float64)
    return _column_sums(*_csc_columns(x)) / n


def _mean_var(x) -> tuple[np.ndarray, np.ndarray]:
    """Mean and unbiased variance of every column in float64, from the stored entries if `x` is sparse."""
    n = x.shape[0]
    mean = _column_means(x)
    if issparse(x):
        indptr, values = _csc_columns(x)
        stored = np.diff(indptr)
        squares = (
            _column_sums(indptr, (values - np.repeat(mean, stored)) ** 2)
            + (n - stored) * mean**2
        )
    else:
        squares = np.sum((np.asarray(x, dtype=np.float64) - mean) ** 2, axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return mean, squares / n * (n / (n - 1) if n > 1 else 0.0)


def _t_test_ind(x0, x1) -> dict[str, np.ndarray]:
    """:func:`scipy.stats.ttest_ind` with its default arguments for every column, from the column sums of sparse input."""
    (mean0, var0), (mean1, var1) = _mean_var(x0), _mean_var(x1)
    n0, n1 = np.float64(x0.shape[0]), np.float64(x1.shape[0])
    df = n0 + n1 - 2.0
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (mean0 - mean1) / np.sqrt(
            ((n0 - 1) * var0 + (n1 - 1) * var1) / df * (1.0 / n0 + 1.0 / n1)
        )
    return {"p_value": 2 * special.stdtr(df, -np.abs(t)), "statistic": t}


@njit(parallel=True, cache=True)
def _rank_sums(
    indptr0: np.ndarray,
    data0: np.ndarray,
    n0: int,
    indptr1: np.ndarray,
    data1: np.ndarray,
    n1: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Rank sum of the first group and tie term ``sum(t**3 - t)`` of every column of two CSC matrices.

    The zeros that are not stored enter as one tied block, so only the stored entries are sorted.
    """
    n_cols = len(indptr0) - 1
    rank_sum = np.empty(n_cols)
    tie_term = np.empty(n_cols)
    for j in prange(n_cols):
        stored0, stored1 = indptr0[j + 1] - indptr0[j], indptr1[j + 1] - indptr1[j]
        values = np.zeros(stored0 + stored1 + 1)
        values[:stored0] = data0[indptr0[j] : indptr0[j + 1]]
        values[stored0:-1] = data1[indptr1[j] : indptr1[j + 1]]
        weight = np.ones(len(values))
        weight[-1] = n0 + n1 - stored0 - stored1
        weight_first = np.zeros(len(values))
        weight_first[:stored0] = 1.0
        weight_first[-1] = n0 - stored0
        order = np.argsort(values)
        if np.isnan(values[order[-1]]):
            rank_sum[j] = tie_term[j] = np.nan
            continue
        total = ties = ranked = 0.0
        start = 0
        while start < len(order):
            count = count_first = 0.0
            end = start
            while end < len(order) and values[order[end]] == values[order[start]]:
                count += weight[order[end]]
                count_first += weight_first[order[end]]
                end += 1
            total += count_first * (ranked + (count + 1) / 2)
            ties += count**3 - count
            ranked += count
            start = end
        rank_sum[j], tie_term[j] = total, ties
    return rank_sum, tie_term


def _mann_whitney_u(x0, x1) -> dict[str, np.ndarray]:
    """:func:`scipy.stats.mannwhitneyu` with its default arguments for every column, ranking only the nonzero entries."""
    n0, n1 = x0.shape[0], x1.shape[0]
    n = n0 + n1
    rank_sum, tie_term = _rank_sums(*_csc_columns(x0), n0, *_csc_columns(x1), n1)
    statistic = rank_sum - n0 * (n0 + 1) / 2
    numerator = statistic - n0 * n1 / 2
    numerator -= 0.5 * np.sign(numerator)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = numerator / np.sqrt(n0 * n1 / 12 * ((n + 1) - tie_term / (n * (n - 1))))
    return {
        "p_value": np.clip(2 * special.ndtr(-np.abs(z)), 0, 1),
        "statistic": statistic,
    }


def _dense(values):
    return values.toarray() if issparse(values) else np.asarray(values)


def _vectorized_test(baseline, comparison, method, paired, options):
    with np.errstate(divide="ignore", invalid="ignore"):
        fold_change = np.log2(_column_means(comparison)) - np.log2(
            _column_means(baseline)
        )
    if method == "t_test" and not (paired or options):
        result = _t_test_ind(baseline, comparison)
    elif (
        method == "wilcoxon"
        and not (paired or options)
        and min(baseline.shape[0], comparison.shape[0]) > 8
    ):
        result = _mann_whitney_u(baseline, comparison)
    else:
        if method == "t_test":
            test = stats.ttest_rel if paired else stats.ttest_ind
        else:
            test = stats.wilcoxon if paired else stats.mannwhitneyu
        tested = test(_dense(baseline), _dense(comparison), axis=0, **options)
        result = {"p_value": tested.pvalue, "statistic": tested.statistic}
    return {"log_fc": fold_change, **result}


def _vectorized_table(baseline, comparison, method, paired, options, n_jobs):
    block_size = max(
        1, _MAX_BLOCK_ELEMENTS // (baseline.shape[0] + comparison.shape[0])
    )
    blocks = [
        slice(start, start + block_size)
        for start in range(0, baseline.shape[1], block_size)
    ]
    if len(blocks) == 1:
        return pd.DataFrame(
            _vectorized_test(baseline, comparison, method, paired, options)
        )
    results = Parallel(n_jobs=n_jobs)(
        delayed(_vectorized_test)(
            baseline[:, block], comparison[:, block], method, paired, options
        )
        for block in blocks
    )
    return pd.DataFrame(
        {
            name: np.concatenate([result[name] for result in results])
            for name in results[0]
        }
    )


def _log2_fold_change(baseline, comparison, axis=-1):
    return np.log2(np.mean(comparison, axis=axis) + 1e-8) - np.log2(
        np.mean(baseline, axis=axis) + 1e-8
    )


def _spawn_rngs(rng, count):
    # pertpy assigns one stream to each variable to make seeded results independent of n_jobs.
    if rng is None:
        return [None] * count
    if isinstance(rng, np.random.BitGenerator):
        rng = np.random.default_rng(rng)
    if isinstance(rng, np.random.Generator):
        return rng.spawn(count)
    if isinstance(rng, np.random.RandomState):
        return [
            np.random.default_rng(int(seed))
            for seed in rng.randint(0, 2**31 - 1, size=count)
        ]
    sequence = (
        rng if isinstance(rng, np.random.SeedSequence) else np.random.SeedSequence(rng)
    )
    return [np.random.default_rng(seed) for seed in sequence.spawn(count)]


def _permutation_test(
    baseline, comparison, *, paired, n_permutations, test_statistic, options
):
    tested = stats.permutation_test(
        [baseline, comparison],
        statistic=test_statistic,
        n_resamples=n_permutations,
        permutation_type="samples" if paired else "independent",
        **options,
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        fold_change = np.log2(np.mean(comparison)) - np.log2(np.mean(baseline))
    return {
        "log_fc": fold_change,
        "p_value": tested.pvalue,
        "statistic": tested.statistic,
    }


def _permutation_table(
    baseline, comparison, *, paired, n_jobs, n_permutations, test_statistic, options
):
    n_variables = baseline.shape[1]
    rng_key = next((key for key in ("rng", "random_state") if key in options), None)
    options_by_variable = (
        [options] * n_variables
        if rng_key is None
        else [
            {**options, rng_key: rng}
            for rng in _spawn_rngs(options[rng_key], n_variables)
        ]
    )
    return pd.DataFrame(
        Parallel(n_jobs=n_jobs)(
            delayed(_permutation_test)(
                _dense(baseline[:, j : j + 1]).ravel(),
                _dense(comparison[:, j : j + 1]).ravel(),
                paired=paired,
                n_permutations=n_permutations,
                test_statistic=test_statistic,
                options=variable_options,
            )
            for j, variable_options in enumerate(options_by_variable)
        )
    )


def _group_indices(obs, column, groups, paired_by):
    # Codes preserve categorical order (including unused levels) and align both conditions.
    pairs = pd.Categorical(obs[paired_by]) if paired_by is not None else None
    pairing_error = (
        "Pairing requires exactly two observations per ID, one in each group"
    )
    if pairs is not None and (
        (pairs.codes < 0).any()
        or (np.bincount(pairs.codes, minlength=len(pairs.categories)) != 2).any()
    ):
        raise ValueError(pairing_error)

    indices = {}
    for group in groups:
        selected = np.flatnonzero(
            obs[column].eq(group).to_numpy(dtype=bool, na_value=False)
        )
        if not len(selected):
            raise ValueError(f"obs[{column!r}] has no observations for group {group!r}")
        if pairs is not None:
            codes = pairs.codes[selected]
            if (np.bincount(codes, minlength=len(pairs.categories)) != 1).any():
                raise ValueError(pairing_error)
            selected = selected[np.argsort(codes)]
        indices[group] = selected
    return indices


def compare_expression_groups(
    adata: "AnnData",
    *,
    method: ExpressionTest,
    column: str,
    baseline: str,
    groups_to_compare: str | Sequence[str] | None = None,
    paired_by: str | None = None,
    mask: str | None = None,
    layer: str | None = None,
    n_jobs: int | None = None,
    n_permutations: int = 1000,
    test_statistic: TestStatistic = _log2_fold_change,
    test_kwargs: Mapping[str, Any] | None = None,
) -> pd.DataFrame:
    """Compare sample groups with T, Wilcoxon/Mann–Whitney, or permutation tests.

    Set `paired_by` to an observation column identifying complete pairs. The
    baseline is the first sample of each test. Reported log fold change is
    log2(comparison mean) minus log2(baseline mean), without a pseudocount.
    The default permutation statistic adds a pseudocount of 1e-8 to each mean.

    Comparisons retain the requested order and sort by raw p-value within each
    group. Benjamini–Hochberg adjustment is global across all non-NaN results.
    `test_kwargs` passes options such as `alternative` or `rng` to SciPy.
    `n_permutations` and `test_statistic` apply to permutation tests.
    """
    if method not in ("t_test", "wilcoxon", "permutation"):
        raise ValueError(f"Unknown expression test: {method!r}")
    if mask is not None:
        selection = adata.var[mask]
        if selection.dtype.kind != "b" or selection.isna().any():
            raise ValueError(f"var[{mask!r}] must contain a complete Boolean mask")
        adata = adata[:, selection.to_numpy(dtype=bool)]
    data = adata.X if layer is None else adata.layers[layer]
    if data is None or not data.shape[1] or data.dtype.kind not in "fiu":
        raise ValueError("Expression matrix must contain at least one numeric variable")
    if not np.isfinite(data.data if issparse(data) else data).all():
        raise ValueError("Expression matrix contains non-finite values")

    if groups_to_compare is None:
        groups = sorted(set(adata.obs[column].dropna()) - {baseline})
    else:
        groups = (
            [groups_to_compare]
            if isinstance(groups_to_compare, str)
            else list(groups_to_compare)
        )
    if not groups:
        raise ValueError("Provide at least one comparison group")
    indices = _group_indices(adata.obs, column, [baseline, *groups], paired_by)
    paired = paired_by is not None
    options = dict(test_kwargs or {})
    baseline_data = data[indices[baseline], :]
    if issparse(data):
        baseline_data = baseline_data.tocsc()

    tables = []
    for group in groups:
        comparison_data = data[indices[group], :]
        if issparse(data):
            comparison_data = comparison_data.tocsc()
        if method == "permutation":
            table = _permutation_table(
                baseline_data,
                comparison_data,
                paired=paired,
                n_jobs=n_jobs,
                n_permutations=n_permutations,
                test_statistic=test_statistic,
                options=options,
            )
        else:
            table = _vectorized_table(
                baseline_data, comparison_data, method, paired, options, n_jobs
            )
        table.insert(0, "variable", adata.var_names.to_numpy())
        tables.append(
            table.sort_values("p_value").assign(comparison=f"{group}_vs_{baseline}")
        )

    table = pd.concat(tables)
    pvalues = table["p_value"].to_numpy(dtype=float)
    adjusted = np.full_like(pvalues, np.nan)
    tested = ~np.isnan(pvalues)
    adjusted[tested] = fdrcorrection(pvalues[tested])[1]
    return table.assign(adj_p_value=adjusted)
