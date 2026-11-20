"""Fixed-effect differential expression on sample-level expression."""

import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from formulaic_contrasts import FormulaicContrasts
from scipy.sparse import issparse
from scipy.stats import t
from statsmodels.stats.multitest import fdrcorrection
from statsmodels.tools.sm_exceptions import SingularMatrixWarning
from statsmodels.tools.tools import pinv_extended, recipr

if TYPE_CHECKING:
    from anndata import AnnData


@dataclass(frozen=True)
class OlsExpressionFit:
    """A sample-aligned fixed-effect fit reused by one or more gene contrasts."""

    design: pd.DataFrame
    _variables: pd.Index = field(repr=False)
    _coefficients: np.ndarray = field(repr=False)
    _covariance: np.ndarray = field(repr=False)
    _variance: np.ndarray = field(repr=False)
    _residual_df: int
    _formula: FormulaicContrasts | None = field(repr=False)

    def cond(self, **conditions) -> pd.Series:
        """Build a design vector for the supplied condition values."""
        if self._formula is None:
            raise ValueError("A numeric design requires explicit contrast vectors")
        return self._formula.cond(**conditions)

    def contrast(self, *, column: str, baseline: str, group_to_compare: str) -> pd.Series:
        """Build a comparison using the levels and encoding of the fitted formula."""
        if self._formula is None:
            raise ValueError("A numeric design requires explicit contrast vectors")
        return self._formula.contrast(column=column, baseline=baseline, group_to_compare=group_to_compare)

    def test_contrasts(
        self, contrasts: np.ndarray | pd.Series | Mapping[str, np.ndarray | pd.Series],
    ) -> pd.DataFrame:
        """Return p-value-ordered estimates and BH-adjusted p-values per contrast."""
        requested = contrasts if isinstance(contrasts, Mapping) else {None: contrasts}
        if not requested:
            raise ValueError("Provide at least one contrast")
        tables = []
        for name, values in requested.items():
            if isinstance(values, pd.Series) and not values.index.equals(self.design.columns):
                raise ValueError(f"Contrast {name!r} index must match the design columns in order")
            vector = np.asarray(values, dtype=np.float64)
            if vector.shape == (1, self.design.shape[1]):
                vector = vector[0]
            if vector.shape != (self.design.shape[1],) or not np.isfinite(vector).all():
                raise ValueError(f"Contrast {name!r} must have one finite weight per design column")
            if np.allclose(vector, 0):
                raise ValueError(f"Contrast {name!r} is all zeros")
            effect = self._coefficients @ vector
            sd = np.sqrt(self._variance * (vector @ self._covariance @ vector))
            statistic = effect * recipr(sd)
            pvalues = 2 * t.sf(np.abs(statistic), self._residual_df)
            adjusted = np.full_like(pvalues, np.nan)
            eligible = ~np.isnan(pvalues)
            if eligible.any():
                adjusted[eligible] = fdrcorrection(pvalues[eligible])[1]
            table = pd.DataFrame(
                {
                    "variable": self._variables,
                    "p_value": pvalues,
                    "t_value": statistic,
                    "sd": sd,
                    "log_fc": effect,
                    "adj_p_value": adjusted,
                    "contrast": name,
                }
            )
            tables.append(table.sort_values("p_value"))
        return pd.concat(tables)


def fit_ols_expression(
    adata: "AnnData",
    *,
    design: str | np.ndarray | pd.DataFrame,
    layer: str | None = None,
    mask: str | None = None,
) -> OlsExpressionFit:
    """Fit sample-level OLS with a formula or positional numeric design.

    Each observation is a sample. Set a layer or Boolean variable mask to
    select the expression values used for fitting.
    """
    if isinstance(design, str) and "|" in design:
        raise ValueError("fit_ols_expression accepts fixed effects only")
    formula = FormulaicContrasts(adata.obs, design) if isinstance(design, str) else None
    frame = formula.design_matrix if formula else design
    if not isinstance(frame, pd.DataFrame):
        values = np.asarray(frame, dtype=np.float64)
        if values.ndim != 2 or values.shape[0] != adata.n_obs:
            raise ValueError("Design must have one row per sample")
        frame = pd.DataFrame(values, index=adata.obs_names)
    elif not frame.index.equals(adata.obs_names):
        raise ValueError("Design index must match the AnnData observation axis in order")
    matrix = frame.to_numpy(dtype=np.float64)
    if not matrix.shape[1] or not np.isfinite(matrix).all():
        raise ValueError("Design must contain finite coefficients")
    if mask is not None:
        selection = adata.var[mask]
        if selection.dtype.kind != "b" or selection.isna().any():
            raise ValueError(f"var[{mask!r}] must contain a complete Boolean mask")
        adata = adata[:, selection.to_numpy(dtype=bool)]
    data = adata.X if layer is None else adata.layers[layer]
    if data is None or not data.shape[1] or data.dtype.kind not in "fiu":
        raise ValueError("Expression matrix must contain at least one numeric variable")
    if issparse(data):
        data = data.tocsc()
    stored = data.data if issparse(data) else data
    if not np.isfinite(stored).all():
        raise ValueError("Expression matrix contains non-finite values")

    inverse, singular_values = pinv_extended(matrix)
    rank = np.linalg.matrix_rank(np.diag(singular_values))
    residual_df = matrix.shape[0] - rank
    if residual_df <= 0:
        raise ValueError("Design must leave positive residual degrees of freedom")
    if rank < matrix.shape[1]:
        warnings.warn("The expression design is rank-deficient", SingularMatrixWarning, stacklevel=2)
    coefficients = np.empty((adata.n_vars, matrix.shape[1]))
    variance = np.empty(adata.n_vars)
    block_size = max(1, 8_000_000 // len(matrix))
    for start in range(0, adata.n_vars, block_size):
        block = slice(start, start + block_size)
        values = data[:, block]
        values = values.toarray() if issparse(values) else values
        coefficients[block] = (inverse @ values).T
        residuals = values - matrix @ coefficients[block].T
        variance[block] = np.sum(residuals**2, axis=0) / residual_df
    return OlsExpressionFit(
        frame.copy(), adata.var_names.copy(), coefficients, inverse @ inverse.T, variance, residual_df, formula,
    )
