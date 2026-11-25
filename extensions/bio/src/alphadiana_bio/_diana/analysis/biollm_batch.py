"""Batch and integration metrics for saved BioLLM embeddings."""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from anndata import AnnData
    from pandas import DataFrame


def benchmark_embedding_batches(
    adata: "AnnData", *, batch_key: str, label_key: str, plot_dir: Path | None = None
) -> tuple["DataFrame", "DataFrame"]:
    """Run the current BioLLM Benchmarker and return its raw and scaled tables."""
    from scib_metrics.benchmark import Benchmarker

    if adata.X is None or not adata.n_vars:
        raise ValueError(
            "Batch evaluation requires the original expression matrix in AnnData.X"
        )
    benchmark = Benchmarker(
        adata,
        batch_key=batch_key,
        label_key=label_key,
        embedding_obsm_keys=["X_emb"],
        n_jobs=6,
    )
    benchmark.benchmark()
    raw = benchmark.get_results(min_max_scale=False)
    scaled = benchmark.get_results(min_max_scale=True)
    if plot_dir is not None:
        import matplotlib.pyplot as plt

        figures = set(plt.get_fignums())
        try:
            benchmark.plot_results_table(
                min_max_scale=False, show=False, save_dir=plot_dir
            )
        finally:
            for figure in set(plt.get_fignums()) - figures:
                plt.close(figure)
    return raw, scaled


def measure_legacy_scib(
    adata: "AnnData", *, batch_key: str, label_key: str, embedding_key: str
) -> tuple["DataFrame", dict[str, float]]:
    """Return raw scIB metrics and the historical integration summary."""
    import numpy as np
    from scib.metrics import metrics

    raw = metrics(
        adata,
        adata_int=adata,
        batch_key=batch_key,
        label_key=label_key,
        embed=embedding_key,
        silhouette_=True,
        graph_conn_=True,
        pcr_=True,
        nmi_=True,
        ari_=True,
    )
    scores = raw[0].to_dict()
    scores["avg_bio"] = np.mean(
        [scores[key] for key in ("NMI_cluster/label", "ARI_cluster/label", "ASW_label")]
    )
    scores["avg_batch"] = np.mean(
        [scores[key] for key in ("graph_conn", "ASW_label/batch")]
    )
    return raw, {
        key: float(value) for key, value in scores.items() if not np.isnan(value)
    }


def measure_legacy_asw(
    adata: "AnnData",
    *,
    dataset: str,
    model_embeddings: dict[str, str],
    label_key: str | None = None,
) -> "DataFrame":
    """Run the historical ASW recipe for cell-type labels or explicitly selected batches."""
    import numpy as np
    import pandas as pd
    from sklearn.metrics import silhouette_score

    if label_key is None:
        label_key = "celltype" if "celltype" in adata.obs else "CellType"
    if not model_embeddings:
        raise ValueError("Supply at least one model embedding")
    labels = adata.obs[label_key].cat.codes.to_numpy()
    records = []
    for model, embedding_key in model_embeddings.items():
        embedding = np.asarray(adata.obsm[embedding_key]).copy()
        embedding[np.isnan(embedding)] = 0
        score = silhouette_score(embedding, labels)
        records.append((dataset, model, score, (score + 1) / 2))
    return pd.DataFrame(records, columns=["data", "model", "raw_asw", "aws"])


def plot_legacy_asw(results: "DataFrame", *, output_path: Path) -> None:
    """Render the historical polar chart from the ASW CSV's data/model/aws columns."""
    import matplotlib.pyplot as plt
    import numpy as np

    if results.empty:
        raise ValueError("Supply at least one ASW result")
    groups = list(results.groupby("data", sort=False))
    angles, width = np.linspace(
        0, 2 * np.pi, len(results) + 2 * len(groups), endpoint=False, retstep=True
    )
    colors = ["#F4D72D", "#1F9A4C", "#1D3D8F", "#DF2723"]
    model_colors = {
        model: colors[index % len(colors)]
        for index, model in enumerate(results["model"].unique())
    }
    figure, ax = plt.subplots(figsize=(10, 8), subplot_kw={"projection": "polar"})
    try:
        ax.set(theta_offset=np.pi / 2, ylim=(-0.7, 1), xticks=[], yticks=[])
        ax.set_frame_on(False)
        ax.grid(False)
        offset = 0
        for dataset, group in groups:
            end = offset + len(group) + 2
            bar_angles = angles[offset + 2 : end]
            ax.bar(
                bar_angles,
                group["aws"],
                width=width,
                color=[model_colors[model] for model in group["model"]],
                edgecolor="white",
                linewidth=2,
            )
            for angle, value, model in zip(
                bar_angles, group["aws"], group["model"], strict=True
            ):
                left = angle > np.pi
                rotation = np.rad2deg(angle + np.pi / 2) + (0 if left else 180)
                ax.text(
                    angle,
                    value + 0.2,
                    model,
                    rotation=rotation,
                    ha="left" if left else "right",
                    va="center",
                    rotation_mode="anchor",
                )
            span = np.linspace(bar_angles[0], bar_angles[-1], 50)
            ax.plot(span, np.full_like(span, -0.1), color="#333333")
            ax.text(
                span.mean(),
                -0.2,
                dataset,
                color="#333333",
                ha="center",
                va="center",
                fontsize=14,
                fontweight="bold",
            )
            guides = np.linspace(angles[offset], angles[offset + 1], 50)
            for level in (0, 0.2, 0.4, 0.6):
                ax.plot(guides, np.full_like(guides, level), color="#bebebe", lw=0.8)
            offset = end
        figure.tight_layout()
        figure.savefig(output_path)
    finally:
        plt.close(figure)


def compare_legacy_asw(cell_type: "DataFrame", batch: "DataFrame") -> "DataFrame":
    """Build the tutorial's wide comparison table from the matching ASW records."""
    import pandas as pd

    keys = ["model", "data"]
    joined = cell_type[[*keys, "aws"]].merge(
        batch[[*keys, "aws"]],
        on=keys,
        suffixes=("_celltype", "_batch"),
        validate="one_to_one",
    )
    if joined.empty:
        raise ValueError(
            "Cell-type and batch ASW files have no matching model and dataset pairs"
        )
    wide = joined.pivot(
        index="model", columns="data", values=["aws_celltype", "aws_batch"]
    )
    metric_types = wide.columns.get_level_values(0)
    wide.columns = [f"{metric}_{data}" for metric, data in wide.columns]
    types = pd.DataFrame(
        [list(metric_types)], index=["Metric Type"], columns=wide.columns
    )
    return pd.concat([types, wide]).rename_axis("model")


def plot_legacy_asw_comparison(results: "DataFrame", *, output_path: Path) -> None:
    """Render the cell-type and batch ASW comparison table from the historical guide."""
    import matplotlib as mpl
    import matplotlib.pyplot as plt
    from plottable import ColumnDefinition, Table

    values = results.drop(index="Metric Type").astype(float)
    values = values.loc[values.mean(axis=1).sort_values().index]
    columns = [
        ColumnDefinition(
            "Dataset", width=1.5, textprops={"ha": "left", "weight": "bold"}
        )
    ]
    columns.extend(
        ColumnDefinition(
            name,
            title=name.split(".")[0],
            width=1,
            textprops={"ha": "center", "bbox": {"boxstyle": "circle", "pad": 0.25}},
            cmap=mpl.cm.PRGn,
            group=results.loc["Metric Type", name],
            formatter="{:.2f}",
        )
        for name in values.columns
    )
    with mpl.rc_context({"svg.fonttype": "none", "pdf.fonttype": 42}):
        figure, ax = plt.subplots(
            figsize=(2 * len(values.columns), 3 + 0.35 * len(values))
        )
        try:
            table = Table(
                values.assign(Dataset=values.index),
                cell_kw={"linewidth": 0, "edgecolor": "k"},
                column_definitions=columns,
                ax=ax,
                row_dividers=True,
                footer_divider=True,
                textprops={"fontsize": 10, "ha": "center"},
                row_divider_kw={"linewidth": 1, "linestyle": (0, (1, 5))},
                col_label_divider_kw={"linewidth": 1, "linestyle": "-"},
                column_border_kw={"linewidth": 1, "linestyle": "-"},
                index_col="Dataset",
            )
            table.autoset_fontcolors(colnames=[*values.columns, "Dataset"])
            figure.savefig(output_path, facecolor=ax.get_facecolor(), dpi=300)
        finally:
            plt.close(figure)
