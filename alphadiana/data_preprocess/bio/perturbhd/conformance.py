"""Offline conformance of canonical Bio metrics against official PerturbHD artifacts."""

from __future__ import annotations

import json
import math
import os
import platform
import shutil
import stat
import statistics
import tempfile
import uuid
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Literal

from alphadiana.scorer.bio.metrics import evaluate_perturb_hd_details
from alphadiana.scorer.bio.models import RankingRow, RankingSubmission

from .contracts import (
    CANONICAL_METRIC_IMPLEMENTATION_DIGEST,
    DATASET_IDS,
    DISPLAY_METHODS,
    OFFICIAL_EVALUATED_STREAMS,
    PerturbHDConformanceCell,
    PerturbHDConformanceEnvironment,
    PerturbHDConformanceReport,
    PerturbHDConformanceUnit,
    unit_id,
)

UPSTREAM_REVISION = "36620ca45f18fb088dd894cea5336744524dff0a"
ANALYSIS_ARCHIVE_SIZE = 130_762_332
ANALYSIS_ARCHIVE_DIGEST = "sha256:0942c05115461f21d1bf2ced4eafa977c5ad43f8ac371c0345cdbfab7d882954"
BUDGET_TOLERANCE = 1e-6
FDR_NO_TIE_TOLERANCE = 1e-6
FDR_TIE_TOLERANCE = 1e-3
MONTE_CARLO_ERROR_REPEATS = 10
_MAX_ARCHIVE_MEMBERS = 2_000
_MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
_MAX_MEMBER_BYTES = 64 * 1024 * 1024

_STREAM_FILES = {
    "gears": "gears",
    "genept_linear": "genept_linear",
    "presage": "presage",
    "replicate": "replicate",
    "train_mean": "train_mean",
}
_DISPLAY_STREAMS = {
    "Mean": "train_mean-tabpfn_100pcs",
    "GEARS": "gears-tabpfn_100pcs",
    "Linear": "genept_linear-tabpfn_100pcs",
    "PRESAGE": "presage-tabpfn_100pcs",
    "Claude": "claude_opus_4_6-score-10000",
    "Replicate": "replicate-tabpfn_100pcs",
    "Replicate Direct": "replicate-AUCell",
}


@dataclass(frozen=True, slots=True)
class OfficialUnit:
    dataset_id: str
    seed: int
    labels: Any
    predictions: dict[str, Any]

    @property
    def unit_id(self) -> str:
        return unit_id(self.dataset_id, self.seed)


def require_analysis_layout(analysis_dir: Path) -> None:
    required = (
        analysis_dir / "mean_effects_aucell",
        analysis_dir / "mean_effects_aucell-pred" / "RidgeCV",
        analysis_dir / "mean_effects_aucell-pred" / "tabpfn_100pcs",
        analysis_dir / "llm_hit_preds" / "score" / "claude-opus-4-6" / "budget10000",
        analysis_dir / "hit_discovery_pathway" / "prioritization-h.all.pq",
        analysis_dir / "hit_discovery_pathway" / "simulation-h.all.pq",
    )
    missing = [path.name for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(f"official analysis layout is incomplete: {missing}")


def load_official_unit(analysis_dir: Path, dataset_id: str, seed: int) -> OfficialUnit:
    pd, np = _data_modules()
    if dataset_id not in DATASET_IDS or seed not in (1, 2, 3):
        raise ValueError("official unit requires a frozen dataset and seed 1, 2, or 3")
    split_name = "all" if dataset_id == "replogle_k562_essential_full" else "gem_split_1"
    label_path = analysis_dir / "mean_effects_aucell" / f"{dataset_id}-h.all-{split_name}.pq"
    labels = _read_parquet(
        label_path,
        {"pert", "pheno", "mean_diff", f"split-{seed}"},
    ).rename(columns={f"split-{seed}": "split", "mean_diff": "effect"})
    labels = labels[labels["split"] == "test"][["pert", "pheno", "effect"]].copy()
    labels["hit"] = labels.groupby("pheno", observed=True)["effect"].transform(
        lambda group: _rank_hits(group, np)
    )
    labels = labels[["pert", "pheno", "hit"]].drop_duplicates(["pert", "pheno"])

    predictions: dict[str, Any] = {}
    for strategy in ("tabpfn_100pcs", "RidgeCV"):
        directory = (
            analysis_dir
            / "mean_effects_aucell-pred"
            / strategy
            / f"{dataset_id}-h.all-{split_name}-{seed}"
        )
        for model, filename in _STREAM_FILES.items():
            frame = _read_parquet(
                directory / f"{filename}.pq",
                {"pert", "pheno", "mean_diff", "split"},
            )
            frame = frame[frame["split"] == "test"][["pert", "pheno", "mean_diff"]]
            frame = frame.rename(columns={"mean_diff": "hit_score"})
            predictions[f"{model}-{strategy}"] = frame

    predictions["replicate-AUCell"] = _direct_replicate(analysis_dir, dataset_id, seed)
    predictions["claude_opus_4_6-score-10000"] = _llm_predictions(
        analysis_dir, dataset_id, seed, split_name, pd
    )
    if set(predictions) != set(OFFICIAL_EVALUATED_STREAMS):
        raise ValueError("loaded prediction streams do not match the official stream set")
    predictions = {name: predictions[name] for name in OFFICIAL_EVALUATED_STREAMS}

    label_index = _ordered_index(labels)
    prediction_indexes = {name: set(_ordered_index(frame)) for name, frame in predictions.items()}
    # This intersection reproduces the published table; it never defines a formal task index.
    shared = [
        key for key in label_index if all(key in keys for keys in prediction_indexes.values())
    ]
    if not shared:
        raise ValueError(f"official unit {dataset_id} seed {seed} has an empty intersection")
    labels = labels.set_index(["pert", "pheno"]).loc[shared].reset_index()
    aligned: dict[str, Any] = {}
    for name, frame in predictions.items():
        indexed = frame.drop_duplicates(["pert", "pheno"]).set_index(["pert", "pheno"])
        aligned[name] = indexed.loc[shared].reset_index()
    return OfficialUnit(dataset_id, seed, labels, aligned)


def _run_official_conformance(
    analysis_dir: Path,
    *,
    analysis_archive_digest: str,
) -> PerturbHDConformanceReport:
    metric_digest = _metric_implementation_digest()
    if metric_digest != CANONICAL_METRIC_IMPLEMENTATION_DIGEST:
        raise RuntimeError(
            "canonical Bio metric implementation changed; review it and update the Gate A pin"
        )
    pd, np = _data_modules()
    analysis_dir = Path(analysis_dir).expanduser().resolve()
    require_analysis_layout(analysis_dir)
    prioritization = _read_parquet(
        analysis_dir / "hit_discovery_pathway" / "prioritization-h.all.pq",
        {"pheno", "target_budget", "recall", "model", "dataset", "split_gem", "ascending", "seed"},
    )
    simulation = _read_parquet(
        analysis_dir / "hit_discovery_pathway" / "simulation-h.all.pq",
        {"pheno", "target_fdr", "recall", "model", "dataset", "split_gem", "ascending", "seed"},
    )

    units: list[PerturbHDConformanceUnit] = []
    actual: dict[tuple[str, int, str], tuple[float, float, bool, tuple[float, ...]]] = {}
    errors: list[str] = []
    for dataset_id in DATASET_IDS:
        for seed in (1, 2, 3):
            try:
                unit = load_official_unit(analysis_dir, dataset_id, seed)
                units.append(_unit_evidence(unit))
                for method, stream in _DISPLAY_STREAMS.items():
                    prediction, tie_path = _finite_predictions(unit.predictions[stream], np)
                    evaluation = _evaluate(prediction, unit.labels)
                    repeats = tuple(
                        (
                            _evaluate(prediction, unit.labels, seed=repeat).aggregate.recall_at_fdr
                            if tie_path
                            else evaluation.aggregate.recall_at_fdr
                        )
                        for repeat in range(MONTE_CARLO_ERROR_REPEATS)
                    )
                    actual[(dataset_id, seed, method)] = (
                        evaluation.aggregate.recall_at_budget,
                        evaluation.aggregate.recall_at_fdr,
                        tie_path,
                        repeats,
                    )
            except (FileNotFoundError, KeyError, TypeError, ValueError) as exc:
                errors.append(f"{unit_id(dataset_id, seed)}: {type(exc).__name__}: {exc}")

    cells: list[PerturbHDConformanceCell] = []
    for dataset_id in DATASET_IDS:
        for method in DISPLAY_METHODS:
            values = [actual.get((dataset_id, seed, method)) for seed in (1, 2, 3)]
            if any(value is None for value in values):
                errors.append(f"{dataset_id}/{method}: missing one or more seed evaluations")
                continue
            complete = [value for value in values if value is not None]
            actual_budget = sum(value[0] for value in complete) / 3
            actual_fdr = sum(value[1] for value in complete) / 3
            tie_path = any(value[2] for value in complete)
            monte_carlo_standard_error = None
            if tie_path:
                monte_carlo_standard_error = _aggregate_standard_error(
                    tuple(value[3] for value in complete)
                )
            official_model = _DISPLAY_STREAMS[method]
            official_budget = _official_aggregate(
                prioritization,
                dataset_id,
                official_model,
                "target_budget",
                0.05,
            )
            official_fdr = _official_aggregate(
                simulation,
                dataset_id,
                official_model,
                "target_fdr",
                0.2,
            )
            cells.extend(
                (
                    _cell(
                        metric="recall_at_budget",
                        dataset_id=dataset_id,
                        method=method,
                        actual=actual_budget,
                        official=official_budget,
                        tolerance=BUDGET_TOLERANCE,
                        tie_path=tie_path,
                    ),
                    _cell(
                        metric="recall_at_fdr",
                        dataset_id=dataset_id,
                        method=method,
                        actual=actual_fdr,
                        official=official_fdr,
                        tolerance=FDR_TIE_TOLERANCE if tie_path else FDR_NO_TIE_TOLERANCE,
                        tie_path=tie_path,
                        monte_carlo_standard_error=monte_carlo_standard_error,
                    ),
                )
            )

    status = (
        "passed"
        if len(units) == 12
        and len(cells) == 56
        and all(cell.passed for cell in cells)
        and not errors
        else "failed"
    )
    return PerturbHDConformanceReport(
        status=status,
        upstream_revision=UPSTREAM_REVISION,
        analysis_archive_digest=analysis_archive_digest,
        adapter_revision="alphaapollo-perturbhd-conformance-v1",
        metric_implementation_digest=metric_digest,
        environment=_conformance_environment(pd, np),
        units=tuple(units),
        cells=tuple(cells),
        errors=tuple(errors),
    )


def verify_analysis_archive(path: Path) -> str:
    with _verified_archive(path) as (_, digest):
        return digest


@contextmanager
def verified_analysis_directory(archive: Path) -> Iterator[tuple[Path, str]]:
    with _verified_archive(archive) as (source, digest):
        with tempfile.TemporaryDirectory(prefix="alphaapollo-perturbhd-") as temporary:
            root = Path(temporary)
            _extract_verified(source, root)
            analysis_dir = root / "analysis_data"
            require_analysis_layout(analysis_dir)
            yield analysis_dir, digest


def run_official_archive_conformance(archive: Path) -> PerturbHDConformanceReport:
    pd, np = _data_modules()
    _conformance_environment(pd, np)
    with verified_analysis_directory(archive) as (analysis_dir, digest):
        return _run_official_conformance(analysis_dir, analysis_archive_digest=digest)


def write_conformance_report(report: PerturbHDConformanceReport, path: Path) -> Path:
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def _rank_hits(group: Any, np: Any) -> Any:
    number = max(1, int(np.floor(0.02 * len(group))))
    threshold = group.nlargest(number).min()
    return group >= threshold


def _aggregate_standard_error(seed_repeats: tuple[tuple[float, ...], ...]) -> float:
    if not seed_repeats or len({len(repeats) for repeats in seed_repeats}) != 1:
        raise ValueError("Monte Carlo seed repeats must form a non-empty rectangular grid")
    repeat_count = len(seed_repeats[0])
    if repeat_count < 2:
        raise ValueError("Monte Carlo standard error requires at least two repeats")
    repeated_aggregates = tuple(
        sum(seed[repeat] for seed in seed_repeats) / len(seed_repeats)
        for repeat in range(repeat_count)
    )
    return statistics.stdev(repeated_aggregates)


def _direct_replicate(analysis_dir: Path, dataset_id: str, seed: int) -> Any:
    if dataset_id == "replogle_k562_essential_full":
        path = analysis_dir / "mean_effects_aucell" / "replogle_k562_gw_full-h.all-all.pq"
    else:
        path = analysis_dir / "mean_effects_aucell" / f"{dataset_id}-h.all-gem_split_2.pq"
    frame = _read_parquet(path, {"pert", "pheno", "mean_diff", f"split-{seed}"})
    frame = frame.rename(columns={f"split-{seed}": "split", "mean_diff": "hit_score"})
    return frame[frame["split"] == "test"][["pert", "pheno", "hit_score"]]


def _llm_predictions(
    analysis_dir: Path, dataset_id: str, seed: int, split_name: str, pd: Any
) -> Any:
    directory = (
        analysis_dir
        / "llm_hit_preds"
        / "score"
        / "claude-opus-4-6"
        / "budget10000"
        / f"{dataset_id}-h.all-{split_name}-{seed}-desc"
    )
    paths = sorted(directory.glob("*.pq"))
    if not paths:
        raise FileNotFoundError(f"missing LLM predictions for {dataset_id} seed {seed}")
    frames = [_read_parquet(path, {"pert", "pheno", "hit_score"}) for path in paths]
    return pd.concat(frames, ignore_index=True)[["pert", "pheno", "hit_score"]]


def _finite_predictions(frame: Any, np: Any) -> tuple[Any, bool]:
    frame = frame.copy()
    tie_path = False
    # Source-specific missing scores are tied below every finite score per phenotype.
    for _, positions in frame.groupby("pheno", observed=True).groups.items():
        scores = frame.loc[positions, "hit_score"].to_numpy(dtype=float)
        if np.isinf(scores).any():
            raise ValueError("official prediction contains an infinite hit score")
        finite = scores[~np.isnan(scores)]
        if np.isnan(scores).any():
            if not finite.size:
                raise ValueError("official prediction phenotype contains only missing scores")
            floor = float(np.nextafter(finite.min(), -np.inf))
            if not math.isfinite(floor):
                raise ValueError("cannot represent a finite score below the official minimum")
            frame.loc[positions, "hit_score"] = np.where(np.isnan(scores), floor, scores)
        if frame.loc[positions, "hit_score"].duplicated().any():
            tie_path = True
    return frame, tie_path


def _evaluate(predictions: Any, labels: Any, *, seed: int = 0) -> Any:
    index = [(row.pert, row.pheno) for row in labels.itertuples()]
    submission = RankingSubmission.validate(
        (RankingRow(row.pert, row.pheno, float(row.hit_score)) for row in predictions.itertuples()),
        index,
    )
    protected = {(row.pert, row.pheno): bool(row.hit) for row in labels.itertuples()}
    return evaluate_perturb_hd_details(
        submission,
        protected,
        budget=0.05,
        fdr=0.2,
        tie_permutations=100,
        seed=seed,
    )


def _ordered_index(frame: Any) -> list[tuple[str, str]]:
    keys = list(zip(frame["pert"], frame["pheno"], strict=True))
    if len(keys) != len(set(keys)):
        raise ValueError("official artifact contains duplicate (pert, pheno) rows")
    return keys


def _unit_evidence(unit: OfficialUnit) -> PerturbHDConformanceUnit:
    perturbations = set(unit.labels["pert"])
    phenotypes = set(unit.labels["pheno"])
    return PerturbHDConformanceUnit(
        unit_id=unit.unit_id,
        official_aligned_rows=len(unit.labels),
        perturbations=len(perturbations),
        phenotypes=len(phenotypes),
        official_evaluated_streams=OFFICIAL_EVALUATED_STREAMS,
    )


def _official_aggregate(
    table: Any,
    dataset_id: str,
    model: str,
    target_column: str,
    target: float,
) -> float:
    split_gem = dataset_id != "replogle_k562_essential_full"
    selected = table[
        (table["dataset"] == dataset_id)
        & (table["model"] == model)
        & (table["split_gem"] == split_gem)
        & (table["ascending"] == False)  # noqa: E712
        & (table[target_column] == target)
    ].copy()
    keys = list(zip(selected["seed"], selected["pheno"], strict=True))
    if len(selected) != 150 or len(keys) != len(set(keys)):
        raise ValueError(
            f"official table keys are incomplete or duplicated for {dataset_id}/{model}"
        )
    phenotype_sets = {
        seed: set(selected.loc[selected["seed"] == seed, "pheno"]) for seed in (1, 2, 3)
    }
    if (
        set(selected["seed"]) != {1, 2, 3}
        or any(len(phenotypes) != 50 for phenotypes in phenotype_sets.values())
        or len({frozenset(phenotypes) for phenotypes in phenotype_sets.values()}) != 1
    ):
        raise ValueError(f"official table coverage is incomplete for {dataset_id}/{model}")
    if any(
        isinstance(value, bool) or not math.isfinite(float(value)) for value in selected["recall"]
    ):
        raise ValueError(f"official table recall is non-finite for {dataset_id}/{model}")
    per_seed = selected.groupby("seed", observed=True)["recall"].mean()
    return float(per_seed.mean())


def _cell(
    *,
    metric: Literal["recall_at_budget", "recall_at_fdr"],
    dataset_id: str,
    method: str,
    actual: float,
    official: float,
    tolerance: float,
    tie_path: bool,
    monte_carlo_standard_error: float | None = None,
) -> PerturbHDConformanceCell:
    error = abs(actual - official)
    displayed_match = round(actual, 3) == round(official, 3)
    passed = error <= tolerance
    return PerturbHDConformanceCell(
        metric=metric,
        dataset_id=dataset_id,
        method=method,
        actual=actual,
        official=official,
        absolute_error=error,
        tolerance=tolerance,
        tie_path=tie_path,
        monte_carlo_standard_error=monte_carlo_standard_error,
        displayed_match=displayed_match,
        passed=passed,
    )


def _read_parquet(path: Path, required: set[str]) -> Any:
    pd, _ = _data_modules()
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"official artifact is missing or a symlink: {path.name}")
    frame = pd.read_parquet(path)
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"official artifact {path.name} is missing columns {missing}")
    return frame


@contextmanager
def _verified_archive(path: Path) -> Iterator[tuple[zipfile.ZipFile, str]]:
    path = Path(path).expanduser()
    try:
        before = os.lstat(path)
    except OSError as exc:
        raise FileNotFoundError("official analysis archive is missing") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise FileNotFoundError("official analysis archive is missing or a symlink")
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise FileNotFoundError("official analysis archive is missing or a symlink") from exc
    try:
        stat_result = os.fstat(descriptor)
        if not stat.S_ISREG(stat_result.st_mode):
            raise FileNotFoundError("official analysis archive is not a regular file")
        if (stat_result.st_dev, stat_result.st_ino) != (before.st_dev, before.st_ino):
            raise RuntimeError("official analysis archive changed while opening")
        if stat_result.st_size != ANALYSIS_ARCHIVE_SIZE:
            raise ValueError("official analysis archive size does not match the pinned size")
        with (
            os.fdopen(descriptor, "rb", closefd=False) as handle,
            tempfile.TemporaryFile() as snapshot,
        ):
            digest = _snapshot_digest(handle, snapshot)
            if digest != ANALYSIS_ARCHIVE_DIGEST:
                raise ValueError("official analysis archive digest does not match the pin")
            snapshot.seek(0)
            with zipfile.ZipFile(snapshot) as source:
                yield source, digest
    finally:
        os.close(descriptor)


def _snapshot_digest(handle: BinaryIO, snapshot: BinaryIO) -> str:
    import hashlib

    digest = hashlib.sha256()
    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
        digest.update(chunk)
        snapshot.write(chunk)
    return f"sha256:{digest.hexdigest()}"


def _extract_verified(source: zipfile.ZipFile, root: Path) -> None:
    infos = source.infolist()
    if len(infos) > _MAX_ARCHIVE_MEMBERS:
        raise ValueError("official analysis archive contains too many members")
    if sum(info.file_size for info in infos) > _MAX_UNCOMPRESSED_BYTES:
        raise ValueError("official analysis archive exceeds the uncompressed size limit")
    for info in infos:
        member = PurePosixPath(info.filename)
        if (
            "\\" in info.filename
            or member.is_absolute()
            or ".." in member.parts
            or any(":" in part for part in member.parts)
            or not member.parts
            or member.parts[0] != "analysis_data"
        ):
            raise ValueError(f"official analysis archive has unsafe member {info.filename!r}")
        if info.file_size > _MAX_MEMBER_BYTES:
            raise ValueError(f"official analysis archive member is too large: {info.filename}")
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise ValueError(f"official analysis archive contains a symlink: {info.filename}")
        destination = root.joinpath(*member.parts)
        if not destination.resolve().is_relative_to(root.resolve()):
            raise ValueError(
                f"official analysis archive escapes extraction root: {info.filename!r}"
            )
        if info.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        with source.open(info) as input_handle, destination.open("xb") as output_handle:
            shutil.copyfileobj(input_handle, output_handle)


def _data_modules() -> tuple[Any, Any]:
    try:
        import numpy as np
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError(
            "PerturbHD conformance requires pandas and pyarrow; "
            "install AlphaApollo with `pip install -e '.[data]'`"
        ) from exc
    return pd, np


def _package_version(name: str) -> str:
    from importlib.metadata import version

    return version(name)


def _conformance_environment(pd: Any, np: Any) -> PerturbHDConformanceEnvironment:
    return PerturbHDConformanceEnvironment(
        python=platform.python_version(),
        numpy=np.__version__,
        pandas=pd.__version__,
        pyarrow=_package_version("pyarrow"),
        monte_carlo_error_repeats=str(MONTE_CARLO_ERROR_REPEATS),
    )


def _metric_implementation_digest() -> str:
    import hashlib

    from alphadiana.scorer.bio import metrics, models

    digest = hashlib.sha256()
    for module in (models, metrics):
        source = Path(module.__file__).resolve()
        digest.update(source.name.encode())
        digest.update(b"\0")
        digest.update(source.read_bytes())
    return f"sha256:{digest.hexdigest()}"


__all__ = [
    "ANALYSIS_ARCHIVE_DIGEST",
    "ANALYSIS_ARCHIVE_SIZE",
    "BUDGET_TOLERANCE",
    "FDR_NO_TIE_TOLERANCE",
    "FDR_TIE_TOLERANCE",
    "MONTE_CARLO_ERROR_REPEATS",
    "UPSTREAM_REVISION",
    "OfficialUnit",
    "require_analysis_layout",
    "run_official_archive_conformance",
    "verify_analysis_archive",
    "verified_analysis_directory",
    "write_conformance_report",
]
