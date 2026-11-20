"""Load and filter observed Human Cytokine Dictionary signatures."""

from pathlib import Path
from typing import Literal

import pandas as pd

_FILENAME = "human_cytokine_dictionary.parquet"
_DIGEST = "sha256:41350c8b9b98ed821ac5bfdc7f63604da4711a157accfd31f4e9db4f3daadea6"


def load_cytokine_dictionary(path: str | Path | None = None) -> pd.DataFrame:
    """Read the published per-cell-type statistics from a local or verified file."""
    if path is None:
        import pooch

        path = pooch.retrieve(
            f"https://exampledata.scverse.org/pertpy/{_FILENAME}",
            known_hash=_DIGEST,
            path=pooch.os_cache("alphadiana") / "metadata",
            fname=_FILENAME,
        )
    return pd.read_parquet(path, engine="pyarrow")


def cytokine_gene_sets(
    dictionary: pd.DataFrame,
    celltype: str,
    *,
    direction: Literal["up", "down"] = "up",
    max_adj_p_value: float = 0.01,
    min_abs_log_fc: float = 1.0,
    exclude_well_biased: bool = True,
) -> dict[str, list[str]]:
    """Collect matching genes per cytokine using inclusive effect and p-value cutoffs."""
    if direction not in ("up", "down"):
        raise ValueError("Choose up or down cytokine signatures")
    celltypes = dictionary["celltype"]
    available = (
        celltypes.cat.categories
        if isinstance(celltypes.dtype, pd.CategoricalDtype)
        else celltypes.unique()
    )
    if celltype not in available:
        raise ValueError(f"Unknown Human Cytokine Dictionary cell type: {celltype!r}")
    effect = dictionary["log_fc"]
    if direction == "down":
        effect = -effect
    selected = (
        celltypes.eq(celltype)
        & dictionary["adj_p_value"].le(max_adj_p_value)
        & effect.ge(min_abs_log_fc)
    )
    if exclude_well_biased:
        selected &= ~dictionary["well_biased"]
    targets = dictionary.loc[selected].groupby("cytokine", observed=True)["gene"]
    return {str(name): genes.tolist() for name, genes in targets}
