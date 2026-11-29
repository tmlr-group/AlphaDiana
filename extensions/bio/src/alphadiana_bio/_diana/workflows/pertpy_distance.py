"""Run the pertpy energy-distance recipe and reopen its saved matrix."""

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory


def run_energy_distance(
    input_path: Path,
    output_dir: Path,
    *,
    groupby: str = "perturbation",
    obsm_key: str = "X_pca",
    groups: Sequence[str] | None = None,
) -> Path:
    """Publish the distance JSON and clustered SVG to a new directory."""
    from anndata import read_h5ad
    from pandas import CategoricalIndex

    from alphadiana.analysis.energy_distance import pairwise_energy_distance

    if output_dir.exists():
        raise FileExistsError(output_dir)
    input_path = input_path.resolve()
    adata = read_h5ad(input_path)
    matrix = pairwise_energy_distance(adata, groupby=groupby, obsm_key=obsm_key, groups=groups)
    digest = hashlib.sha256()
    with input_path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    axis = matrix.index
    categories = None
    if isinstance(axis, CategoricalIndex):
        categories = {"labels": axis.categories.tolist(), "ordered": axis.ordered}
    payload = {
        "schema_version": 1,
        "method": "edistance",
        "cell_wise_metric": "euclidean",
        "bootstrap": False,
        "input": {"path": str(input_path), "sha256": digest.hexdigest()},
        "groupby": groupby,
        "obsm_key": obsm_key,
        "groups": axis.tolist(),
        "group_categories": categories,
        "distances": matrix.to_numpy().tolist(),
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir.parent) as temporary:
        bundle = Path(temporary) / "bundle"
        bundle.mkdir()
        artifact = bundle / "distance.json"
        artifact.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        render_saved_heatmap(artifact, bundle / "heatmap.svg")
        bundle.rename(output_dir)
    return output_dir / "distance.json"


def render_saved_heatmap(artifact: Path, output: Path) -> None:
    """Render the notebook's clustered heatmap from a saved distance JSON."""
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    from seaborn import clustermap

    data = json.loads(artifact.read_text(encoding="utf-8"))
    if (
        data["schema_version"] != 1
        or data["method"] != "edistance"
        or data["cell_wise_metric"] != "euclidean"
        or data["bootstrap"] is not False
    ):
        raise ValueError("Unsupported energy-distance artifact")
    labels = data["groups"]
    values = np.asarray(data["distances"], dtype=np.float64)
    if (
        not isinstance(labels, list)
        or not labels
        or any(not isinstance(label, str) for label in labels)
        or len(set(labels)) != len(labels)
        or values.shape != (len(labels), len(labels))
        or not np.isfinite(values).all()
    ):
        raise ValueError("Invalid energy-distance groups or matrix")
    categories = data["group_categories"]
    if categories is None:
        axis = pd.Index(labels, name=data["groupby"])
    else:
        axis = pd.CategoricalIndex(
            labels, categories=categories["labels"], ordered=categories["ordered"], name=data["groupby"],
        )
        if axis.hasnans:
            raise ValueError("Saved group label is absent from the categorical axis")
    frame = pd.DataFrame(values, index=axis, columns=axis)
    clustering = len(frame) > 1
    plot = clustermap(frame, robust=True, figsize=(10, 10), row_cluster=clustering, col_cluster=clustering)
    try:
        plot.savefig(output)
    finally:
        plt.close(plot.fig)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="compute distances and render the heatmap")
    run.add_argument("input", type=Path, help="local H5AD with an existing representation")
    run.add_argument("output_dir", type=Path, help="new output directory")
    run.add_argument("--groupby", default="perturbation")
    run.add_argument("--obsm-key", default="X_pca")
    run.add_argument("--group", action="append", help="select a group in the given order; repeat to add groups")
    render = commands.add_parser("render", help="reopen a saved distance JSON as a heatmap")
    render.add_argument("artifact", type=Path)
    render.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            artifact = run_energy_distance(
                args.input,
                args.output_dir,
                groupby=args.groupby,
                obsm_key=args.obsm_key,
                groups=args.group,
            )
            print(artifact)
        else:
            render_saved_heatmap(args.artifact, args.output)
    except ModuleNotFoundError as error:
        parser.exit(1, f"{parser.prog}: {error}. Install AlphaDiana with the 'bio-distance' extra.\n")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
