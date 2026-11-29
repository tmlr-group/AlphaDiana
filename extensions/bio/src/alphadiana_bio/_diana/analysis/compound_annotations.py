"""Look up public identifiers for observed compounds."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from numbers import Real
from typing import TYPE_CHECKING, Literal

import pandas as pd

if TYPE_CHECKING:
    from anndata import AnnData

_COLUMNS = ["pubchem_name", "pubchem_ID", "smiles"]
_LOGGER = logging.getLogger(__name__)


def _pubchem_cid(identifier: object) -> int | None:
    if isinstance(identifier, str) and identifier.strip().isdecimal():
        identifier = int(identifier)
    if (
        isinstance(identifier, Real)
        and not isinstance(identifier, bool)
        and identifier > 0
        and identifier % 1 == 0
    ):
        return int(identifier)
    return None


# Field and synonym selection follows pertpy 9829c1a2 (MIT).
def lookup_compounds(
    identifiers: Sequence[str | int], *, by: Literal["name", "cid"] = "name"
) -> pd.DataFrame:
    """Return PubChem records in request order, including missing records."""
    import pubchempy as pcp

    if by not in ("name", "cid"):
        raise ValueError(f"Unknown PubChem identifier type {by!r}")
    query = pd.Index(identifiers, name="identifier")
    keys = (
        query.astype("string").str.replace(r"^\s+$", "", regex=True)
        if by == "name"
        else pd.Index([_pubchem_cid(value) for value in identifiers], dtype=object)
    )
    cache = {}
    next_request = 0.0

    def pace() -> None:
        # PubChem allows five requests per second. Record lookup and synonyms
        # each make a request.
        nonlocal next_request
        now = time.monotonic()
        wait = next_request - now
        if wait > 0:
            time.sleep(wait)
        next_request = time.monotonic() + 0.2

    for key in keys.dropna().unique():
        if key == "":
            continue
        try:
            pace()
            if by == "cid":
                record = pcp.Compound.from_cid(key)
            else:
                hits = pcp.get_compounds(key, "name")
                if not hits:
                    continue
                record = hits[0]
        except pcp.NotFoundError:
            continue
        except pcp.BadRequestError:
            if by == "cid":
                continue
            raise
        pace()
        synonyms = record.synonyms
        cache[key] = (
            synonyms[0] if synonyms else None,
            record.cid,
            record.connectivity_smiles,
        )
    records = [cache.get(key, (None, None, None)) for key in keys]
    table = pd.DataFrame(records, index=query, columns=_COLUMNS)
    table["pubchem_ID"] = table["pubchem_ID"].astype("Int64")
    return table


def annotate_compounds(
    adata: AnnData,
    *,
    query_id: str = "perturbation",
    by: Literal["name", "cid"] = "name",
    verbosity: int | Literal["all"] = 5,
    copy: bool = False,
) -> AnnData:
    """Attach reported name, nullable CID and connectivity SMILES to observations."""
    obs = adata.obs
    if query_id not in obs:
        raise ValueError(f"Missing compound identifier column obs[{query_id!r}]")
    if verbosity != "all" and (not isinstance(verbosity, int) or verbosity < 0):
        raise ValueError("verbosity must be a non-negative integer or 'all'")
    result = lookup_compounds(obs[query_id], by=by).set_axis(obs.index)
    missing = result["pubchem_ID"].isna()
    if missing.all():
        raise ValueError(f"No PubChem matches for obs[{query_id!r}]")
    if verbosity and missing.any():
        unmatched = obs.loc[missing, query_id].dropna().unique().tolist()
        if unmatched:
            _LOGGER.info(
                "%d unique identifiers in obs[%r], %d not found in PubChem. Unmatched: %s",
                obs[query_id].nunique(dropna=False),
                query_id,
                len(unmatched),
                unmatched if verbosity == "all" else unmatched[:verbosity],
            )
    available = result.columns.difference(obs.columns, sort=False)
    if copy:
        adata = adata.copy()
    adata.obs = pd.concat([obs, result[available]], axis=1)
    return adata
