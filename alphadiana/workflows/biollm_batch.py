"""Write reopenable reports for the BioLLM saved-embedding evaluation recipes."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from alphadiana.analysis.biollm_batch import (
    benchmark_embedding_batches,
    compare_legacy_asw,
    measure_legacy_asw,
    measure_legacy_scib,
    plot_legacy_asw,
    plot_legacy_asw_comparison,
)

_BIOLLM_REVISION = "23b5f46080c3c76c27f809ca07b3b51cd49efea6"


def _read_asw_csv(path: Path):
    import pandas as pd

    return pd.read_csv(path, keep_default_na=False, dtype={"data": str, "model": str})


def run_batch_report(
    input_path: Path,
    output_dir: Path,
    *,
    batch_key: str,
    label_key: str,
    legacy_embedding_key: str | None = None,
) -> Path:
    """Write the current Benchmarker report or the historical scIB integration report."""
    from anndata import read_h5ad

    if output_dir.exists():
        raise FileExistsError(output_dir)
    adata = read_h5ad(input_path)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir.parent) as directory:
        pending = Path(directory) / "report"
        pending.mkdir()
        if legacy_embedding_key is None:
            raw, scaled = benchmark_embedding_batches(
                adata, batch_key=batch_key, label_key=label_key, plot_dir=pending
            )
            raw.to_csv(pending / "batch_effect_raw.csv")
            scaled.to_csv(pending / "batch_effect_bench.csv")
            recipe, backend = "batch_effect", "scib-metrics"
        else:
            raw, scores = measure_legacy_scib(
                adata,
                batch_key=batch_key,
                label_key=label_key,
                embedding_key=legacy_embedding_key,
            )
            raw.to_csv(pending / "scib_raw.csv")
            (pending / "scib_summary.json").write_text(
                json.dumps(scores, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )
            recipe, backend = "scib_eval", "scib"
        manifest = {
            "biollm_revision": _BIOLLM_REVISION,
            "recipe": recipe,
            "versions": {
                name: version(name)
                for name in (backend, "scanpy", "scikit-learn", "pandas")
            },
            "source": str(input_path.resolve()),
            "cell_count": adata.n_obs,
            "batch_key": batch_key,
            "label_key": label_key,
            "embedding_key": legacy_embedding_key
            if legacy_embedding_key is not None
            else "X_emb",
        }
        (pending / "report.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        pending.rename(output_dir)
    return output_dir / "report.json"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for method in ("batch", "legacy-scib"):
        cmd = commands.add_parser(method)
        cmd.add_argument("input", type=Path)
        cmd.add_argument("output_dir", type=Path)
        cmd.add_argument("--batch-key", required=True)
        cmd.add_argument("--label-key", required=True)
    commands.choices["legacy-scib"].add_argument("--embedding-key", default="X_emb")
    asw = commands.add_parser("legacy-asw")
    asw.add_argument("input", type=Path)
    asw.add_argument("output", type=Path)
    asw.add_argument("--dataset", required=True)
    asw.add_argument("--label-key")
    asw.add_argument(
        "--model", nargs=2, metavar=("NAME", "OBSM_KEY"), action="append", required=True
    )
    polar = commands.add_parser("plot-asw")
    polar.add_argument("scores", type=Path, nargs="+")
    polar.add_argument("output", type=Path)
    comparison = commands.add_parser("compare-asw")
    comparison.add_argument("cell_type", type=Path)
    comparison.add_argument("batch", type=Path)
    comparison.add_argument("output", type=Path)
    comparison.add_argument("--plot", type=Path)
    args = parser.parse_args(argv)
    if args.command in ("batch", "legacy-scib"):
        print(
            run_batch_report(
                args.input,
                args.output_dir,
                batch_key=args.batch_key,
                label_key=args.label_key,
                legacy_embedding_key=getattr(args, "embedding_key", None),
            )
        )
    elif args.command == "legacy-asw":
        from anndata import read_h5ad

        models = dict(args.model)
        if len(models) != len(args.model):
            parser.error("Model names must be unique")
        adata = read_h5ad(args.input)
        result = measure_legacy_asw(
            adata,
            dataset=args.dataset,
            model_embeddings=models,
            label_key=args.label_key,
        )
        result.to_csv(args.output, index=False)
    elif args.command == "plot-asw":
        import pandas as pd

        plot_legacy_asw(
            pd.concat([_read_asw_csv(path) for path in args.scores]),
            output_path=args.output,
        )
    else:
        table = compare_legacy_asw(
            _read_asw_csv(args.cell_type), _read_asw_csv(args.batch)
        )
        table.to_csv(args.output)
        if args.plot:
            plot_legacy_asw_comparison(table, output_path=args.plot)


if __name__ == "__main__":
    main()
