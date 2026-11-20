"""edgeR quasi-likelihood fits and differential-expression contrasts."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from scipy.sparse import issparse

from alphadiana.analysis._expression_design import ExpressionDesign, selected_counts

if TYPE_CHECKING:
    from anndata import AnnData
    from rpy2.robjects import ListVector
    from rpy2.robjects.packages import Package


@dataclass(frozen=True)
class EdgeRExpressionFit:
    """Fitted quasi-likelihood model reused by one or more contrasts."""

    _fit: "ListVector" = field(repr=False)
    _engine: "Package" = field(repr=False)
    _design: ExpressionDesign = field(repr=False)

    @property
    def design(self) -> pd.DataFrame:
        return self._design.frame.copy()

    def cond(self, **conditions) -> pd.Series:
        """Build a design vector for the supplied condition values."""
        return self._design.require_formula().cond(**conditions)

    def contrast(
        self, *, column: str, baseline: str, group_to_compare: str
    ) -> pd.Series:
        """Compare two levels using the encoding of the fitted design."""
        return self._design.require_formula().contrast(
            column=column,
            baseline=baseline,
            group_to_compare=group_to_compare,
        )

    def test_contrasts(
        self,
        contrasts: np.ndarray | pd.Series | Mapping[str | None, np.ndarray | pd.Series],
    ) -> pd.DataFrame:
        """Run glmQLFTest and return BH-adjusted edgeR results ordered by p-value."""
        from rpy2.robjects import default_converter, numpy2ri, pandas2ri

        tables = []
        with default_converter.context():
            for name, vector in self._design.contrasts(contrasts):
                with (default_converter + numpy2ri.converter).context() as conversion:
                    contrast = conversion.py2rpy(vector)
                test = self._engine.glmQLFTest(self._fit, contrast=contrast)
                tags = self._engine.topTags(
                    test,
                    n=float("inf"),
                    adjust_method="BH",
                    sort_by="PValue",
                )
                table_r = tags.rx2("table")
                with (default_converter + pandas2ri.converter).context() as conversion:
                    table = conversion.rpy2py(table_r)
                table = table.rename(
                    columns={
                        "PValue": "p_value",
                        "logFC": "log_fc",
                        "FDR": "adj_p_value",
                    },
                )
                tables.append(
                    table.rename_axis("variable").reset_index().assign(contrast=name)
                )
        return pd.concat(tables)


def fit_edger_expression(
    adata: "AnnData",
    *,
    design: str | np.ndarray | pd.DataFrame,
    layer: str | None = None,
    mask: str | None = None,
    **kwargs,
) -> EdgeRExpressionFit:
    """Fit the original edgeR DGEList, normalization, dispersion and QL pipeline."""
    adata, counts = selected_counts(
        adata, layer=layer, mask=mask, integer_tolerance=1e-6
    )
    design = ExpressionDesign.from_samples(adata.obs, design)
    try:
        from rpy2.robjects import default_converter, numpy2ri, pandas2ri
        from rpy2.robjects.packages import PackageNotInstalledError, importr
    except (ImportError, OSError, ValueError) as error:
        raise ImportError(
            "edgeR expression requires alphadiana[bio-edger] and a working R installation"
        ) from error

    expression = counts.T.toarray() if issparse(counts) else counts.T
    table = pd.DataFrame(expression, index=adata.var_names, columns=adata.obs_names)
    with default_converter.context():
        try:
            engine = importr("edgeR")
        except PackageNotInstalledError as error:
            raise ImportError(
                "Install Bioconductor edgeR in the R library used by rpy2"
            ) from error

        with (default_converter + pandas2ri.converter).context() as conversion:
            expression_r = conversion.py2rpy(table)
            samples_r = conversion.py2rpy(adata.obs)
        with (default_converter + numpy2ri.converter).context() as conversion:
            design_r = conversion.py2rpy(design.frame.to_numpy())
        dge = engine.DGEList(counts=expression_r, samples=samples_r)
        dge = engine.calcNormFactors(dge)
        dge = engine.estimateDisp(dge, design=design_r)
        fit = engine.glmQLFit(dge, design=design_r, **kwargs)
    return EdgeRExpressionFit(fit, engine, design)
