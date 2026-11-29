"""Annotate observed genes and conditions using published drug metadata."""

from __future__ import annotations

from collections import ChainMap
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import pandas as pd

from alphadiana.analysis.drug_interactions import load_drug_interactions
from alphadiana.analysis.gene_set_enrichment import load_chembl_gene_sets

if TYPE_CHECKING:
    from anndata import AnnData

DrugSource = Literal["chembl", "dgidb", "pharmgkb"]
DrugIdentifier = Literal["target", "compound", "disease"]

_MOA_FILE = "repurposing_drugs_20200324.txt"
_MOA_DIGEST = "sha256:9c3a08b9d4369fe4257dc9aa763d682fc5ef6b7dd0615534bb44f92b48bc287b"


# Source column and annotation semantics follow pertpy 9829c1a2 (MIT).
def _drug_gene_pairs(source: DrugSource, path: str | Path | None) -> pd.DataFrame:
    if source == "chembl":
        catalog = load_chembl_gene_sets(path)
        groups = dict(ChainMap(*catalog.values()))
        pairs = pd.Series(groups, name="gene").rename_axis("label").explode()
        return pairs.reset_index().assign(kind="compound")
    table = load_drug_interactions(source, path)
    if source == "dgidb":
        return table.rename(
            columns={"drug_claim_name": "label", "gene_claim_name": "gene"}
        )[["label", "gene"]].assign(kind="compound")

    return pd.DataFrame(
        {
            "label": table["Compound|Disease"],
            "gene": table["Gene"],
            "kind": table["Type"].map({"Chemical": "compound", "Disease": "disease"}),
        }
    )


def annotate_drug_genes(
    adata: AnnData,
    *,
    source: DrugSource = "chembl",
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Map HGNC feature names to sorted, unique observed association labels."""
    pairs = _drug_gene_pairs(source, path)
    columns = {}
    for kind in ("compound", "disease") if source == "pharmgkb" else ("compound",):
        matched = pairs.loc[pairs["kind"].eq(kind)].dropna(subset=["label", "gene"])
        values = matched.groupby("gene")["label"].agg(
            lambda labels: "|".join(sorted(set(labels)))
        )
        columns[f"{kind}s"] = adata.var_names.map(values).fillna("")
    if copy:
        adata = adata.copy()
    adata.var = adata.var.assign(**columns)
    return adata


def lookup_drug_annotations(
    identifiers: Sequence[str],
    *,
    source: DrugSource = "chembl",
    kind: DrugIdentifier = "target",
    path: str | Path | None = None,
) -> pd.Series:
    """Return one match flag per supplied identifier, in input order."""
    if kind not in ("target", "compound", "disease"):
        raise ValueError(f"Unknown identifier kind: {kind!r}")
    if kind == "disease" and source != "pharmgkb":
        raise ValueError("Disease lookup is available in PharmGKB")
    pairs = _drug_gene_pairs(source, path)
    known = (
        pairs["gene"]
        if kind == "target"
        else pairs.loc[pairs["kind"].eq(kind), "label"]
    )
    query = pd.Index(identifiers, name="identifier")
    return pd.Series(query.isin(known.dropna()), index=query, name="matched")


def load_mechanism_of_action(path: str | Path | None = None) -> pd.DataFrame:
    """Read the CLUE Repurposing Hub's frozen perturbagen, MoA and target columns."""
    if path is None:
        import pooch

        path = pooch.retrieve(
            f"https://exampledata.scverse.org/pertpy/{_MOA_FILE}",
            known_hash=_MOA_DIGEST,
            path=pooch.os_cache("alphadiana") / "metadata",
            fname=_MOA_FILE,
        )
    return pd.read_table(path, skiprows=9)[["pert_iname", "moa", "target"]]


def annotate_mechanism_of_action(
    adata: AnnData,
    *,
    query_id: str = "perturbation",
    target: str | None = None,
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Join CLUE annotations case-insensitively to observations in input order."""
    obs = adata.obs
    query = obs[query_id].str.lower()
    if target is not None:
        requested_targets = obs[target]
    metadata = load_mechanism_of_action(path)
    keys = metadata["pert_iname"].str.lower()
    metadata = metadata.loc[keys.notna() & keys.isin(query.dropna())]
    if metadata.empty:
        raise ValueError(f"No CLUE perturbagen matches for obs[{query_id!r}]")
    if query_id != "pert_iname":
        metadata = metadata.drop(columns="pert_iname")
    columns = {
        key: f"{key}_fromMeta" if key in obs else key for key in metadata.columns
    }
    if set(columns.values()).intersection(obs.columns):
        raise ValueError(
            "Existing columns conflict with the generated CLUE annotations"
        )
    matches = metadata.set_index(keys.loc[metadata.index])
    if not matches.index.is_unique:
        raise ValueError("CLUE perturbagen names must be unique for the requested IDs")
    annotations = matches.reindex(query).set_axis(obs.index).rename(columns=columns)

    if target is not None:
        reference_targets = annotations[columns["target"]]
        confirmed = [
            pd.notna(value) and pd.notna(reference) and str(value) in str(reference)
            for value, reference in zip(
                requested_targets, reference_targets, strict=True
            )
        ]
        annotations = annotations.where(pd.Series(confirmed, index=obs.index), axis=0)
    if copy:
        adata = adata.copy()
    adata.obs = obs.assign(**annotations)
    return adata
