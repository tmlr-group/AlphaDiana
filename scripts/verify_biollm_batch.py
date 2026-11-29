"""Compare Diana with fixed BioLLM batch evaluators on a saved embedding H5AD."""

import argparse
import ast
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree


def _reference_function(source, name, **namespace):
    # Importing BioTask would also load all model backends for this metrics check.
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    function = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    exec(  # noqa: S102 - the operator supplies the trusted pinned reference source.
        compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"),
        namespace,
    )
    return namespace[name]


def _svg_labels(path):
    return [
        node.text
        for node in ElementTree.parse(path).iter()
        if node.tag.rsplit("}", 1)[-1] == "text"
    ]


def main():
    import numpy as np
    import pandas as pd
    import scanpy as sc
    import scib
    from anndata import read_h5ad
    from scib_metrics.benchmark import Benchmarker
    from sklearn.metrics import silhouette_score

    from alphadiana.analysis.biollm_batch import (
        benchmark_embedding_batches,
        measure_legacy_asw,
        measure_legacy_scib,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "biollm_source",
        type=Path,
        help="BioLLM checkout or archive at revision 23b5f46",
    )
    parser.add_argument(
        "input", type=Path, help="H5AD with expression data and obsm['X_emb']"
    )
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--batch-key", required=True)
    parser.add_argument("--label-key", required=True)
    args = parser.parse_args()
    upstream = args.output_dir / "upstream"
    diana = args.output_dir / "diana"
    upstream.mkdir(parents=True, exist_ok=False)
    diana.mkdir()
    adata = read_h5ad(args.input)
    captured = []

    class CaptureBenchmarker(Benchmarker):
        def benchmark(self):
            super().benchmark()
            captured.append(self)

    batch_effect = _reference_function(
        args.biollm_source / "biollm/tasks/cell_embedding.py",
        "batch_effect",
        Benchmarker=CaptureBenchmarker,
    )
    task = SimpleNamespace(
        args=SimpleNamespace(
            batch_key=args.batch_key, obs_key=args.label_key, output_dir=str(upstream)
        )
    )
    batch_effect(task, adata.copy())
    raw, scaled = benchmark_embedding_batches(
        adata.copy(), batch_key=args.batch_key, label_key=args.label_key, plot_dir=diana
    )
    pd.testing.assert_frame_equal(
        raw, captured[0].get_results(), check_exact=False, atol=1e-7, rtol=1e-7
    )
    pd.testing.assert_frame_equal(scaled, captured[0].get_results(min_max_scale=True))
    assert scaled.to_csv() == (upstream / "batch_effect_bench.csv").read_text(
        encoding="utf-8"
    )
    assert _svg_labels(upstream / "scib_results.svg") == _svg_labels(
        diana / "scib_results.svg"
    )
    raw.to_csv(diana / "batch_effect_raw.csv")
    scaled.to_csv(diana / "batch_effect_bench.csv")
    print(
        f"Current batch effect: {raw.shape[1]} raw and scaled columns, CSV and SVG labels match"
    )

    sc.pp.neighbors(adata, use_rep="X_emb")
    scib_eval = _reference_function(
        args.biollm_source / "biollm/evaluate/integration.py",
        "scib_eval",
        np=np,
        scib=scib,
    )
    reference = scib_eval(adata.copy(), args.batch_key, args.label_key, "X_emb")
    raw_scib, summary = measure_legacy_scib(
        adata.copy(),
        batch_key=args.batch_key,
        label_key=args.label_key,
        embedding_key="X_emb",
    )
    assert reference.keys() == summary.keys()
    np.testing.assert_allclose(
        list(reference.values()),
        [summary[key] for key in reference],
        atol=1e-7,
        rtol=1e-7,
    )
    raw_scib.to_csv(diana / "scib_raw.csv")
    pd.Series(summary).to_json(diana / "scib_summary.json", indent=2)
    print(f"Historical scIB: {len(summary)} defined metrics and summaries match")

    for label in (args.label_key, args.batch_key):
        cells = adata.copy()
        cells.obsm["X_emb"][0, 0] = np.nan
        expected = cells.obsm["X_emb"].copy()
        expected[np.isnan(expected)] = 0
        silhouette = silhouette_score(expected, cells.obs[label].cat.codes.values)
        result = measure_legacy_asw(
            cells,
            dataset=args.input.stem,
            model_embeddings={"saved": "X_emb"},
            label_key=label,
        )
        np.testing.assert_allclose(
            result.loc[0, ["raw_asw", "aws"]].astype(float),
            [silhouette, (silhouette + 1) / 2],
        )
        assert np.isnan(cells.obsm["X_emb"][0, 0])
    print(
        "Historical ASW: raw and scaled label/batch scores match the documented recipe"
    )


if __name__ == "__main__":
    main()
