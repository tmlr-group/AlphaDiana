"""Load the public DGIdb and PharmGKB tables used by pertpy."""

from pathlib import Path
from typing import Literal
from zipfile import ZipFile

import pandas as pd

InteractionSource = Literal["dgidb", "pharmgkb"]

_ASSETS = {
    "dgidb": (
        "dgidb.tsv",
        "sha256:08af778126a4f22a10fddb7fe06745df07f068ce76c016fe22c59c524ef3de9c",
    ),
    "pharmgkb": (
        "pharmgkb.zip",
        "sha256:ca20b775126c8b4fbbf4d735aa296ab401f2bd3b320320ecbcaa9a56ac911784",
    ),
}


# Filtering and column conventions follow pertpy 9829c1a2.
# MIT, see third_party/pertpy-LICENSE.txt. PharmGKB data is CC BY-SA 4.0.
def load_drug_interactions(
    source: InteractionSource,
    path: str | Path | None = None,
) -> pd.DataFrame:
    """Read a frozen reference or a local TSV or PharmGKB ZIP."""
    if source not in _ASSETS:
        raise ValueError(f"Unknown drug interaction source: {source!r}")
    if path is None:
        try:
            import pooch
        except ImportError as error:
            raise ImportError(
                "Automatic interaction downloads require alphadiana[bio-enrichment-data]"
            ) from error
        filename, digest = _ASSETS[source]
        path = pooch.retrieve(
            f"https://exampledata.scverse.org/pertpy/{filename}",
            known_hash=digest,
            path=pooch.os_cache("alphadiana") / "gene-sets",
            fname=filename,
        )
    path = Path(path)
    if source == "dgidb":
        return pd.read_table(
            path, dtype={"drug_claim_name": "str", "gene_claim_name": "str"}
        )
    identifier_types = {"Entity1_name": "str", "Entity2_name": "str"}
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive, archive.open("relationships.tsv") as member:
            table = pd.read_table(member, dtype=identifier_types)
    else:
        table = pd.read_table(path, dtype=identifier_types)

    keep = (
        table["Association"].ne("not associated")
        & table["Entity1_type"].eq("Gene")
        & table["Entity2_type"].isin(["Chemical", "Disease"])
    )
    return (
        table.loc[keep]
        .drop(columns=["Entity1_type", "Entity1_id", "Entity2_id"])
        .rename(
            columns={
                "Entity1_name": "Gene",
                "Entity2_name": "Compound|Disease",
                "Entity2_type": "Type",
            }
        )
    )


def load_interaction_gene_sets(
    source: InteractionSource,
    *,
    category_name: str | None = None,
    path: str | Path | None = None,
) -> dict[str, dict[str, list[str]]]:
    """Group interaction labels and their gene lists by a named table column."""
    table = load_drug_interactions(source, path)
    if source == "dgidb":
        label, gene = "drug_claim_name", "gene_claim_name"
        default_category = "interaction_type"
    else:
        label, gene = "Compound|Disease", "Gene"
        default_category = "Type"
    category = default_category if category_name is None else category_name
    if category not in table:
        raise ValueError(f"Category column {category!r} is absent in {source}")
    values = table[category].astype(object)
    groups = values.where(values.notna(), "Unknown/Other")

    catalog = {}
    for group, rows in table.groupby(groups):
        catalog[str(group)] = (
            rows.groupby(label)[gene]
            .agg(lambda members: members.dropna().tolist())
            .to_dict()
        )
    return catalog
