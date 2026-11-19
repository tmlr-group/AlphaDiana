"""Evaluate a saved BioLLM cell embedding and reopen its clustering report."""

import argparse
import hashlib
import json
from collections.abc import Sequence
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from anndata import AnnData


def cluster_embedding(adata: "AnnData", *, label_key: str) -> tuple["AnnData", dict[str, float]]:
    """Run the BioLLM clustering stage on the existing `X_emb` representation.

    Return an annotation-only AnnData with the input cell axis, embedding,
    labels, neighbors, Leiden labels and UMAP coordinates.
    """
    import scanpy as sc
    from anndata import AnnData

    from alphadiana.analysis.cell_embedding import measure_embedding_clusters

    if label_key == "leiden":
        raise ValueError("Reference labels must use a column other than 'leiden'")
    labels = adata.obs[[label_key]]
    if labels[label_key].isna().any():
        raise ValueError(f"obs[{label_key!r}] must contain complete labels")
    if not adata.obs_names.is_unique:
        raise ValueError("Cell identifiers must be unique")
    palette = {
        key: deepcopy(adata.uns[key])
        for key in (f"{label_key}_colors", "leiden_colors")
        if key in adata.uns
    }
    annotated = AnnData(obs=labels.copy(), obsm={"X_emb": adata.obsm["X_emb"].copy()}, uns=palette)
    sc.pp.neighbors(annotated, use_rep="X_emb")
    sc.tl.leiden(annotated)
    scores = measure_embedding_clusters(annotated, label_key=label_key)
    sc.tl.umap(annotated, min_dist=0.3)
    return annotated, scores


def plot_clustering_umap(adata: "AnnData", *, label_key: str, output_path: Path) -> None:
    """Plot the two original panels from saved coordinates and labels."""
    import matplotlib.pyplot as plt
    import scanpy as sc

    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    try:
        sc.pl.umap(adata, color="leiden", ax=axes[0], show=False, legend_loc="on data")
        axes[0].set_title("Leiden Clustering")
        sc.pl.umap(adata, color=label_key, ax=axes[1], show=False, legend_loc=None)
        axes[1].set_title("True Cell Types")
        figure.tight_layout()
        figure.savefig(output_path)
    finally:
        plt.close(figure)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_clustering_report(input_path: Path, output_dir: Path, *, label_key: str) -> Path:
    """Publish H5AD, metric JSON and UMAP PDF to a new directory."""
    from anndata import read_h5ad

    if output_dir.exists():
        raise FileExistsError(output_dir)
    source = input_path.resolve()
    source_hash = _sha256(source)
    inputs = read_h5ad(source, backed="r")
    try:
        annotated, scores = cluster_embedding(inputs, label_key=label_key)
    finally:
        inputs.file.close()
    manifest = {
        "schema_version": 1,
        "source": {"path": str(source), "sha256": source_hash},
        "label_key": label_key,
        "embedding_key": "X_emb",
        "umap_min_dist": 0.3,
        "cell_count": annotated.n_obs,
        "versions": {
            name: version(name)
            for name in (
                "anndata", "scanpy", "igraph", "leidenalg", "scikit-learn",
                "umap-learn", "numpy", "scipy", "pandas", "matplotlib",
            )
        },
        "scores": scores,
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir.parent) as directory:
        pending = Path(directory) / "report"
        pending.mkdir()
        plot_clustering_umap(annotated, label_key=label_key, output_path=pending / "cluster_umap.pdf")
        cell_path = pending / "cells.h5ad"
        annotated.write_h5ad(cell_path)
        manifest["cell_artifact"] = {"path": cell_path.name, "sha256": _sha256(cell_path)}
        (pending / "clustering.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        pending.rename(output_dir)
    return output_dir / "clustering.json"


def render_clustering_report(report_path: Path, output_path: Path) -> None:
    """Reopen a report bundle and render its UMAP without the input H5AD."""
    from anndata import read_h5ad

    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["schema_version"] != 1 or report["cell_artifact"]["path"] != "cells.h5ad":
        raise ValueError("Unsupported clustering report")
    path = report_path.with_name("cells.h5ad")
    if _sha256(path) != report["cell_artifact"]["sha256"]:
        raise ValueError("The saved H5AD hash does not match the clustering report")
    cells = read_h5ad(path)
    plot_clustering_umap(cells, label_key=report["label_key"], output_path=output_path)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="cluster a saved embedding and write a report")
    run.add_argument("input", type=Path)
    run.add_argument("output_dir", type=Path)
    run.add_argument("--label-key", required=True)
    render = commands.add_parser("render", help="plot a saved report")
    render.add_argument("report", type=Path)
    render.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            print(run_clustering_report(args.input, args.output_dir, label_key=args.label_key))
        else:
            render_clustering_report(args.report, args.output)
    except ModuleNotFoundError as error:
        parser.exit(1, f"Install alphadiana[bio-clustering] to use this workflow: {error}\n")


if __name__ == "__main__":
    main()
