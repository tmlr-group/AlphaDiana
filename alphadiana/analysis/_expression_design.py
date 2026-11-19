"""Shared sample design and contrast validation for expression backends."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from formulaic_contrasts import FormulaicContrasts
from scipy.sparse import issparse

if TYPE_CHECKING:
    from anndata import AnnData


@dataclass(frozen=True)
class ExpressionDesign:
    frame: pd.DataFrame
    formula: FormulaicContrasts | None

    @classmethod
    def from_samples(cls, obs: pd.DataFrame, design: str | np.ndarray | pd.DataFrame):
        formula = None
        if isinstance(design, str):
            if "|" in design:
                raise ValueError("This backend accepts fixed effects only")
            formula = FormulaicContrasts(obs, design)
            design = formula.design_matrix
        if not isinstance(design, pd.DataFrame):
            values = np.asarray(design, dtype=np.float64)
            if values.ndim != 2 or values.shape[0] != len(obs):
                raise ValueError("Design must have one row per sample")
            design = pd.DataFrame(values, index=obs.index)
        if not design.index.equals(obs.index):
            raise ValueError(
                "Design index must match the AnnData observation axis in order"
            )
        values = design.to_numpy(dtype=np.float64)
        if not values.shape[1] or not np.isfinite(values).all():
            raise ValueError("Design must contain finite coefficients")
        if formula is None:
            design = pd.DataFrame(values, index=design.index, columns=design.columns)
        return cls(design.copy(), formula)

    def require_formula(self) -> FormulaicContrasts:
        if self.formula is None:
            raise ValueError("A numeric design requires explicit contrast vectors")
        return self.formula

    def contrasts(
        self,
        contrasts: np.ndarray | pd.Series | Mapping[str | None, np.ndarray | pd.Series],
        *,
        allow_row_vector: bool = False,
    ) -> Iterator[tuple[str | None, np.ndarray]]:
        requested = contrasts if isinstance(contrasts, Mapping) else {None: contrasts}
        if not requested:
            raise ValueError("Provide at least one contrast")
        for name, values in requested.items():
            if isinstance(values, pd.Series) and not values.index.equals(
                self.frame.columns
            ):
                raise ValueError(
                    f"Contrast {name!r} index must match the design columns in order"
                )
            vector = np.asarray(values, dtype=np.float64)
            if allow_row_vector and vector.shape == (1, self.frame.shape[1]):
                vector = vector[0]
            if vector.shape != (self.frame.shape[1],) or not np.isfinite(vector).all():
                raise ValueError(
                    f"Contrast {name!r} must have one finite weight per design column"
                )
            if np.allclose(vector, 0):
                raise ValueError(f"Contrast {name!r} is all zeros")
            yield name, vector


def selected_expression(adata: "AnnData", *, layer: str | None, mask: str | None):
    """Return a feature-selected view and the requested expression matrix."""
    if mask is not None:
        selection = adata.var[mask]
        if selection.dtype.kind != "b" or selection.isna().any():
            raise ValueError(f"var[{mask!r}] must contain a complete Boolean mask")
        adata = adata[:, selection.to_numpy(dtype=bool)]
    data = adata.X if layer is None else adata.layers[layer]
    if data is None or not data.shape[1] or data.dtype.kind not in "fiu":
        raise ValueError("Expression matrix must contain at least one numeric variable")
    stored = data.data if issparse(data) else data
    if not np.isfinite(stored).all():
        raise ValueError("Expression matrix contains non-finite values")
    return adata, data


def selected_counts(
    adata: "AnnData",
    *,
    layer: str | None,
    mask: str | None,
    integer_tolerance: float = 0,
):
    """Select finite, non-negative sample-by-feature counts."""
    adata, counts = selected_expression(adata, layer=layer, mask=mask)
    sparse = issparse(counts)
    stored = counts.data if sparse else counts
    has_negative = (counts < 0).nnz > 0 if sparse else (counts < 0).any()
    if has_negative:
        raise ValueError("This backend requires non-negative integer expression counts")
    if stored.dtype.kind == "f":
        deviation = np.abs(stored - np.rint(stored))
        invalid = (
            deviation >= integer_tolerance if integer_tolerance else deviation != 0
        )
        if invalid.any():
            raise ValueError(
                "This backend requires non-negative integer expression counts"
            )
    return adata, counts
