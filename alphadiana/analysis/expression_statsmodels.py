"""Statsmodels regression and random-intercept differential expression."""

import math
import warnings
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import statsmodels.api as sm
from joblib import Parallel, delayed, effective_n_jobs
from numba import get_num_threads, set_num_threads
from scipy import stats
from scipy.sparse import issparse
from statsmodels.stats.multitest import fdrcorrection
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from statsmodels.tools.tools import recipr

from alphadiana.analysis._expression_design import ExpressionDesign, selected_expression
from alphadiana.analysis._random_intercept import (
    _random_intercept_contrast,
    _random_intercept_response_fits,
    parse_random_effects,
    random_effect_codes,
)
from alphadiana.analysis.expression_ols import OlsExpressionFit, fit_ols_expression

if TYPE_CHECKING:
    from anndata import AnnData


def _dense_block(data, start: int, stop: int, *, copy: bool = False) -> np.ndarray:
    block = data[:, start:stop]
    if issparse(block):
        return block.toarray()
    return block.copy() if copy else block


def _fit_regressions(model, values, design, options):
    return [model(column, design, **options).fit() for column in values.T]


@contextmanager
def _limit_threads(n_features: int):
    previous = get_num_threads()
    set_num_threads(min(previous, n_features))
    try:
        yield
    finally:
        set_num_threads(previous)


class _MixedModelDiagnostics(Sequence):
    """Lazily fit per-feature Statsmodels diagnostic models on the fitted data."""

    def __init__(self, data, design, groups):
        self._data = data.copy()
        self._design = design.copy()
        self._groups = groups

    def __len__(self):
        return self._data.shape[1]

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(len(self))[index]]
        values = self._data[:, [index]]
        if issparse(values):
            values = values.toarray()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)
            return sm.MixedLM(values[:, 0], self._design, groups=self._groups).fit()


@dataclass(frozen=True)
class StatsmodelsExpressionFit:
    """A fit for Statsmodels regression or REML with one random intercept."""

    _design: ExpressionDesign = field(repr=False)
    _variables: pd.Index = field(repr=False)
    models: Sequence = field(repr=False)
    _mixed_blocks: tuple | None = field(default=None, repr=False)

    @property
    def design(self) -> pd.DataFrame:
        return self._design.frame.copy()

    def cond(self, **conditions) -> pd.Series:
        """Build a design vector for the supplied condition values."""
        return self._design.require_formula().cond(**conditions)

    def contrast(
        self, *, column: str, baseline: str, group_to_compare: str
    ) -> pd.Series:
        """Compare levels using the encoding of the fitted design."""
        return self._design.require_formula().contrast(
            column=column,
            baseline=baseline,
            group_to_compare=group_to_compare,
        )

    def test_contrasts(
        self,
        contrasts: np.ndarray | pd.Series | Mapping[str | None, np.ndarray | pd.Series],
    ) -> pd.DataFrame:
        """Test coefficients and return p-value-ordered, BH-adjusted contrasts."""
        tables = []
        for name, vector in self._design.contrasts(contrasts, allow_row_vector=True):
            if self._mixed_blocks is not None:
                blocks = []
                for block in self._mixed_blocks:
                    with _limit_threads(len(block[0])):
                        blocks.append(
                            _random_intercept_contrast(
                                np.ascontiguousarray(vector), *block
                            )
                        )
                effect, sd, df = map(np.concatenate, zip(*blocks, strict=True))
                use_t = True
            else:
                matrix = np.atleast_2d(vector)
                results = [getattr(model, "_results", model) for model in self.models]
                effect = np.array(
                    [
                        np.dot(matrix, model.params.ravel(order="F")).item()
                        for model in results
                    ]
                )
                sd = np.array(
                    [
                        np.sqrt(model.cov_params(r_matrix=matrix)).item()
                        for model in results
                    ]
                )
                df = np.array(
                    [
                        getattr(model, "df_resid_inference", model.df_resid)
                        for model in results
                    ]
                )
                use_t = np.array(
                    [getattr(model, "use_t", False) for model in results], dtype=bool
                )
            statistic = effect * recipr(sd)
            pvalues = 2 * np.where(
                use_t,
                stats.t.sf(np.abs(statistic), df),
                stats.norm.sf(np.abs(statistic)),
            )
            table = pd.DataFrame(
                {
                    "variable": self._variables,
                    "p_value": pvalues,
                    "t_value": statistic,
                    "sd": sd,
                    "log_fc": effect,
                },
            ).sort_values("p_value")
            tested = table["p_value"].notna()
            table["adj_p_value"] = np.nan
            table.loc[tested, "adj_p_value"] = fdrcorrection(
                table.loc[tested, "p_value"]
            )[1]
            tables.append(table.assign(contrast=name))
        return pd.concat(tables)


def fit_statsmodels_expression(
    adata: "AnnData",
    *,
    design: str | np.ndarray | pd.DataFrame,
    regression_model: type = sm.OLS,
    layer: str | None = None,
    mask: str | None = None,
    n_jobs: int | None = None,
    **model_options,
) -> OlsExpressionFit | StatsmodelsExpressionFit:
    """Fit OLS, a Statsmodels regression class, or a single random intercept.

    Specify a mixed model as `~condition + (1 | donor)`. Supply a family,
    offsets, or other constructor arguments as keyword options for GLM.
    """
    fixed, random = (
        parse_random_effects(design) if isinstance(design, str) else (design, [])
    )
    if not random and regression_model is sm.OLS and not model_options:
        return fit_ols_expression(adata, design=fixed, layer=layer, mask=mask)
    if len(random) > 1:
        raise ValueError("Only one random intercept is supported")
    if random and (regression_model is not sm.OLS or model_options):
        raise ValueError("A random intercept requires OLS without extra model options")
    adata, data = selected_expression(adata, layer=layer, mask=mask)
    formula = ExpressionDesign.from_samples(adata.obs, fixed)
    if issparse(data):
        data = data.tocsc()
    block_size = max(1, 8_000_000 // max(adata.n_obs, 1))
    if random:
        codes, n_groups = random_effect_codes(adata.obs, random[0])
        matrix = np.ascontiguousarray(formula.frame, dtype=np.float64)
        blocks = []
        for start in range(0, adata.n_vars, block_size):
            values = _dense_block(data, start, start + block_size)
            with _limit_threads(values.shape[1]):
                blocks.append(
                    _random_intercept_response_fits(
                        np.ascontiguousarray(values.T, dtype=np.float64),
                        matrix,
                        codes,
                        n_groups,
                    )
                )
        return StatsmodelsExpressionFit(
            formula,
            adata.var_names.copy(),
            _MixedModelDiagnostics(data, formula.frame, codes),
            tuple(blocks),
        )

    workers = effective_n_jobs(n_jobs if n_jobs is not None else 1)
    block_size = min(
        block_size, 1 if workers == 1 else math.ceil(adata.n_vars / (4 * workers))
    )
    fit_jobs = (
        delayed(_fit_regressions)(
            regression_model,
            _dense_block(data, start, start + block_size, copy=True),
            formula.frame,
            model_options,
        )
        for start in range(0, adata.n_vars, block_size)
    )
    models = tuple(
        model for block in Parallel(n_jobs=n_jobs)(fit_jobs) for model in block
    )
    return StatsmodelsExpressionFit(formula, adata.var_names.copy(), models)
