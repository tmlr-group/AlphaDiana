"""Sample-level expression tests within Milo neighborhoods."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.sparse import issparse

from alphadiana.analysis._expression_design import selected_counts, selected_expression
from alphadiana.analysis._milo_statistics import _weighted_bh
from alphadiana.analysis._random_intercept import parse_random_effects
from alphadiana.analysis.milo_abundance import _memberships

if TYPE_CHECKING:
    from anndata import AnnData

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.
logger = logging.getLogger(__name__)


def fit_milo_neighborhood_expression(
    cells: AnnData,
    neighborhoods: AnnData,
    *,
    design: str,
    column: str,
    baseline: str,
    group_to_compare: str,
    solver: Literal["pydeseq2", "statsmodels"] = "pydeseq2",
    layer: str | None = None,
    sample_col: str | None = None,
    min_n_cells_per_sample: int = 3,
    min_count: int = 3,
    subset_nhoods: Sequence[int] | None = None,
    fit_kwargs: Mapping | None = None,
) -> pd.DataFrame:
    """Test summed sample counts within each neighborhood and retain skipped rows."""
    from formulaic import Formula
    from scanpy.get import aggregate
    from statsmodels.stats.multitest import fdrcorrection
    from statsmodels.tools.sm_exceptions import PerfectSeparationError

    if solver == "pydeseq2":
        from alphadiana.analysis.expression_pydeseq2 import (
            fit_pydeseq2_expression as fit,
        )
    elif solver == "statsmodels":
        import statsmodels.api as sm

        from alphadiana.analysis.expression_statsmodels import (
            fit_statsmodels_expression as fit,
        )
    else:
        raise ValueError("Choose the pydeseq2 or statsmodels solver")
    _, random_effects = parse_random_effects(design)
    if random_effects:
        raise ValueError("Neighborhood expression tests do not support random effects")
    samples = neighborhoods.uns["sample_col"] if sample_col is None else sample_col
    covariates = sorted(Formula(design).required_variables)
    if column not in covariates or baseline == group_to_compare:
        raise ValueError("Choose a design covariate and two distinct contrast levels")
    if samples in covariates:
        raise ValueError("The sample identifier cannot also be a design covariate")
    if min_n_cells_per_sample < 1 or min_count < 0:
        raise ValueError("Require at least one cell per sample and a nonnegative count")
    validate_expression = (
        selected_counts if solver == "pydeseq2" else selected_expression
    )
    validate_expression(cells, layer=layer, mask=None)
    if not cells.var_names.is_unique:
        raise ValueError("Gene names must be unique")
    sample_obs = cells.obs[[samples, *covariates]].drop_duplicates().set_index(samples)
    sample_obs = sample_obs.loc[sample_obs.index.notna()]
    if not sample_obs.index.is_unique:
        raise ValueError("Each sample must have a single value per design covariate")

    memberships = _memberships(cells, neighborhoods).tocsc()
    memberships.eliminate_zeros()
    shape = (neighborhoods.n_vars, cells.n_vars)
    logfc = np.full(shape, np.nan, dtype=np.float32)
    pvalues = np.full(shape, np.nan)
    gene_fdr = np.full(shape, np.nan)
    performed = np.zeros(shape[0], dtype=bool)
    selected = range(shape[0]) if subset_nhoods is None else tuple(subset_nhoods)
    if any(
        isinstance(i, (bool, np.bool_))
        or not isinstance(i, (int, np.integer))
        or not -shape[0] <= i < shape[0]
        for i in selected
    ):
        raise ValueError("subset_nhoods must contain valid neighborhood positions")
    positions = list(dict.fromkeys(i % shape[0] for i in selected))
    options = dict(fit_kwargs or {})
    use_nb_glm = solver == "statsmodels" and "regression_model" not in options
    failures: Counter[str] = Counter()

    for j in positions:
        members = memberships.indices[memberships.indptr[j] : memberships.indptr[j + 1]]
        if members.size == 0:
            continue
        subset = cells[members]
        cell_counts = subset.obs[samples].value_counts()
        kept = cell_counts.index[cell_counts >= min_n_cells_per_sample]
        if not {baseline, group_to_compare}.issubset(sample_obs.loc[kept, column]):
            continue
        try:
            pseudobulk = aggregate(
                subset[subset.obs[samples].isin(kept)],
                by=samples,
                func="sum",
                layer=layer,
            )
        except (ValueError, RuntimeError) as exc:
            failures[f"pseudobulk failed ({type(exc).__name__})"] += 1
            continue
        counts = pseudobulk.layers["sum"]
        pseudobulk.X = counts.toarray() if issparse(counts) else counts
        for name in covariates:
            pseudobulk.obs[name] = (
                pseudobulk.obs[samples].map(sample_obs[name]).astype("category")
            )
        keep_genes = np.asarray(pseudobulk.X.sum(axis=0)).ravel() >= min_count
        if keep_genes.sum() < 2:
            continue
        pseudobulk = pseudobulk[:, keep_genes].copy()
        fit_options = options.copy()
        if use_nb_glm:
            library_sizes = np.asarray(pseudobulk.X.sum(axis=1)).ravel()
            fit_options.setdefault("regression_model", sm.GLM)
            fit_options.setdefault("family", sm.families.NegativeBinomial(alpha=1.0))
            fit_options.setdefault(
                "offset", np.log(np.where(library_sizes > 0, library_sizes, 1))
            )
        try:
            model = fit(pseudobulk, design=design, **fit_options)
            contrast = model.contrast(
                column=column, baseline=baseline, group_to_compare=group_to_compare
            )
            tested = model.test_contrasts(contrast)
        except (
            ValueError,
            np.linalg.LinAlgError,
            FloatingPointError,
            RuntimeError,
            PerfectSeparationError,
        ) as exc:
            failures[str(exc).splitlines()[0] if str(exc) else type(exc).__name__] += 1
            continue
        indices = cells.var_names.get_indexer(tested["variable"])
        logfc[j, indices] = tested["log_fc"]
        pvalues[j, indices] = tested["p_value"]
        gene_fdr[j, indices] = tested["adj_p_value"]
        valid = ~np.isnan(pvalues[j])
        if np.isnan(gene_fdr[j, valid]).any():
            gene_fdr[j, valid] = fdrcorrection(pvalues[j, valid])[1]
        performed[j] = True

    if failures:
        reason, _ = failures.most_common(1)[0]
        logger.warning(
            "Skipped %d of %d selected Milo neighborhoods after model failures. "
            "Most frequent reason: %s",
            sum(failures.values()),
            len(positions),
            reason,
        )

    with np.errstate(divide="ignore"):
        weights = 1 / neighborhoods.var["kth_distance"].to_numpy(dtype=float)
    spatial_fdr = np.empty_like(pvalues)
    for position, pvalue in enumerate(pvalues.T):
        spatial_fdr[:, position] = _weighted_bh(pvalue, weights)
    return pd.DataFrame(
        {
            "nhood": np.repeat(neighborhoods.var_names.to_numpy(), shape[1]),
            "variable": np.tile(cells.var_names.to_numpy(), shape[0]),
            "log_fc": logfc.ravel(),
            "p_value": pvalues.ravel(),
            "adj_p_value": gene_fdr.ravel(),
            "pval_corrected_across_nhoods": spatial_fdr.ravel(),
            "test_performed": np.repeat(performed, shape[1]),
        }
    )
