"""Serve read-only analyses of one operator-supplied public H5AD over MCP."""

import argparse
import asyncio
from pathlib import Path

from anndata import AnnData, read_h5ad
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from alphadiana.analysis.cell_embedding import measure_embedding_clusters
from alphadiana.analysis.energy_distance import pairwise_energy_distance

_MAX_CELLS = 4096
_MAX_COMPONENTS = 512
_MAX_GROUPS = 32


def make_server(
    cells: AnnData,
    *,
    artifact_id: str,
    groupby: str | None = None,
    distance_embedding: str = "X_pca",
    label_key: str | None = None,
    cluster_key: str = "leiden",
    cluster_embedding: str = "X_emb",
) -> Server:
    """Bind the catalog and its analysis inputs before the first tool call."""
    if not artifact_id.strip() or len(artifact_id) > 128:
        raise ValueError("artifact_id must contain 1–128 characters")
    if not 1 <= cells.n_obs <= _MAX_CELLS or not cells.obs_names.is_unique:
        raise ValueError(f"Expected 1–{_MAX_CELLS} uniquely identified cells")
    missing = {key for key in (groupby, label_key) if key is not None} - set(cells.obs)
    if label_key is not None and cluster_key not in cells.obs:
        missing.add(cluster_key)
    if missing:
        raise ValueError(f"Missing configured obs columns: {sorted(missing)}")

    server = Server("diana-single-cell")
    catalog = []
    if groupby is not None:
        _check_embedding(cells, distance_embedding)
        catalog.append(
            types.Tool(
                name="single_cell_energy_distance",
                description="Measure pairwise energy distance on the approved cell embedding.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "groups": {
                            "description": "Ordered group labels. Omit to measure all groups.",
                            "type": "array",
                            "items": {"type": "string", "maxLength": 128},
                            "minItems": 1,
                            "maxItems": _MAX_GROUPS,
                        },
                    },
                    "additionalProperties": False,
                },
            )
        )
    if label_key is not None:
        _check_embedding(cells, cluster_embedding)
        catalog.append(
            types.Tool(
                name="single_cell_clustering_scores",
                description="Measure the six BioLLM scores on approved saved cluster assignments.",
                inputSchema={"type": "object", "additionalProperties": False},
            )
        )
    if not catalog:
        raise ValueError("Enable energy distance with groupby or clustering scores with label_key")

    @server.list_tools()
    async def list_tools():
        return catalog

    @server.call_tool()
    async def call_tool(name, arguments):
        artifact = {"artifact_id": artifact_id, "n_cells": cells.n_obs}
        if name == "single_cell_energy_distance" and groupby is not None:
            groups = arguments.get("groups")
            if groups is None and cells.obs[groupby].nunique() > _MAX_GROUPS:
                raise ValueError(f"Select up to {_MAX_GROUPS} groups explicitly")
            frame = pairwise_energy_distance(
                cells, groupby=groupby, obsm_key=distance_embedding, groups=groups
            )
            return {
                "artifact": artifact,
                "groupby": groupby,
                "embedding_key": distance_embedding,
                "groups": frame.index.tolist(),
                "matrix": frame.to_numpy().tolist(),
            }
        if name == "single_cell_clustering_scores" and label_key is not None:
            scores = measure_embedding_clusters(
                cells, label_key=label_key, embedding_key=cluster_embedding, cluster_key=cluster_key
            )
            return {
                "artifact": artifact,
                "label_key": label_key,
                "cluster_key": cluster_key,
                "embedding_key": cluster_embedding,
                "scores": scores,
            }
        raise ValueError(f"Unknown tool {name!r}")

    return server


def _check_embedding(cells: AnnData, key: str) -> None:
    matrix = cells.obsm[key]
    if matrix.ndim != 2 or not 1 <= matrix.shape[1] <= _MAX_COMPONENTS:
        raise ValueError(f"obsm[{key!r}] must have 1–{_MAX_COMPONENTS} components")


async def _serve(server: Server) -> None:
    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("h5ad", type=Path)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--groupby", help="Enable energy distance using this obs column")
    parser.add_argument("--distance-embedding", default="X_pca")
    parser.add_argument("--label-key", help="Enable BioLLM scoring using this reference obs column")
    parser.add_argument("--cluster-key", default="leiden")
    parser.add_argument("--cluster-embedding", default="X_emb")
    args = parser.parse_args()
    cells = read_h5ad(args.h5ad, backed="r")
    try:
        asyncio.run(
            _serve(
                make_server(
                    cells,
                    artifact_id=args.artifact_id,
                    groupby=args.groupby,
                    distance_embedding=args.distance_embedding,
                    label_key=args.label_key,
                    cluster_key=args.cluster_key,
                    cluster_embedding=args.cluster_embedding,
                )
            )
        )
    finally:
        cells.file.close()


if __name__ == "__main__":
    main()
