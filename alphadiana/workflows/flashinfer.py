"""Carry a frozen smoke10 into a full run without generating those tasks again."""

from copy import deepcopy
import json
from pathlib import Path

from alphadiana.data_preprocess.flashinfer import read_manifest, select_definitions
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.store import ResultStore


def prepare_full_run(config, source_path: Path) -> Path:
    """Seed a new result JSONL under the standard run lease; originals stay read-only.

    Call with the resolved configuration returned by the public example's recipe.
    The normal Runner checkpoint then skips all ten imported samples, including
    scored zeros. A repeated preparation only verifies the existing import.
    """
    from alphadiana.analysis.flashinfer import report
    from alphadiana.benchmarks.flashinfer_bench.benchmark import FlashInferBenchmark
    from alphadiana.workflows.runner import Runner
    from alphacore.storage import atomic_bytes

    if (
        config.benchmark_name != "flashinfer_bench"
        or config.benchmark_config.get("stage") != "full"
        or config.redo_all
    ):
        raise ValueError("Smoke reuse requires a full FlashInfer run without redo_all")
    errors = FlashInferBenchmark.validate_experiment_config(config)
    if errors:
        raise ValueError("; ".join(errors))
    source = Artifacts(source_path)
    source_digest = source.result_digest()
    protocol = config.metadata.get("flashinfer_protocol")
    saved_protocol = (
        source.manifest()
        .get("config_metadata", {})
        .get("metadata", {})
        .get("flashinfer_protocol")
    )
    if not protocol or not protocol.get("model_revision") or protocol != saved_protocol:
        raise ValueError("Smoke and full generation protocols differ or are missing")
    manifest_path = Path(config.benchmark_config["manifest_path"])
    manifest = read_manifest(
        manifest_path, Path(config.benchmark_config["dataset_root"])
    )
    select_definitions(manifest, "full")  # Do not bypass the full inventory gate.
    summary = report(source.path.parent, source.path.stem, manifest_path, "smoke10")
    records = source.records(latest=False)
    names = select_definitions(manifest, "smoke10")
    if (
        len(records) != 10
        or summary["recorded_definitions"] != 10
        or {r["task_id"] for r in records} != set(names)
        or any(r["score_status"] != "valid_scored" for r in records)
    ):
        raise ValueError("Reuse requires ten unique scored smoke tasks with no retries")
    if any(
        r["task_metadata"]["flashinfer"]["language"]
        != config.benchmark_config.get("language", "triton")
        for r in records
    ):
        raise ValueError("Smoke and full output languages differ")
    # Compare the actual prompt as well as its recorded version/hash.
    tasks = {
        t.task_id: t for t in FlashInferBenchmark().load_tasks(config.benchmark_config)
    }
    if any(r["problem"] != tasks[r["task_id"]].problem for r in records):
        raise ValueError("Smoke and full prompts differ")
    if source.result_digest() != source_digest:
        raise ValueError("Smoke results changed during reuse validation")
    reuse = {"source": str(source.path), "sha256": source_digest}
    imported = [
        dict(
            deepcopy(r),
            artifact_origin=str(source.artifact_root(r)),
            flashinfer_reuse=reuse,
        )
        for r in records
    ]
    store = ResultStore(config.output_dir, config.run_id)
    target = Path(store.path).resolve()
    if target == source.path:
        raise ValueError("Full reuse requires a new run_id")
    owner = Runner(config)
    owner.acquire_run()
    try:
        if target.exists():
            current = Artifacts(target).records(latest=False)
            if current[:10] != imported or any(
                r["task_id"] in names for r in current[10:]
            ):
                raise ValueError(
                    "Existing full run does not retain this exact smoke import"
                )
        else:
            # Publish the complete seed atomically while holding the run lease.
            # Interrupted writes cannot leave a partial ten-task import.
            content = "".join(
                json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n"
                for r in imported
            ).encode("utf-8")
            atomic_bytes(target, content)
        # JSONL is authoritative; rebuilding also recovers an interrupted import
        # without appending attempts or regenerating any candidate.
        store.rebuild_task_views()
    finally:
        owner.teardown()
    return target
