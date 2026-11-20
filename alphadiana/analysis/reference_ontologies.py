"""Open the ontology versions used in the pertpy mapping tutorial."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from bionty_base import CellLine, Gene


def load_reference_ontology(entity: Literal["cell_line", "human_gene"]) -> CellLine | Gene:
    """Return the pinned Bionty ontology for inspection, lookup and search."""
    import bionty_base as bt

    if entity == "cell_line":
        return bt.CellLine(source="clo", version="2022-03-21")
    if entity == "human_gene":
        return bt.Gene(organism="human", source="ensembl", version="release-110")
    raise ValueError(f"Unknown reference ontology {entity!r}")
