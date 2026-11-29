"""Run a real four-cell subset with Diana's normal benchmark/agent/scorer runner."""

from __future__ import annotations

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import alphadiana as ad
from alphaapollo.domains.bio.db_on.evidence import read_episode
from alphaapollo.domains.bio.db_on.inputs import require, sha
from alphadiana.benchmarks.retrospective_perturbhd.inputs import Archive
from alphadiana.results.artifacts import Artifacts


def check_startup(archive, directory, cells, splits):
    records = Artifacts(directory / "evaluation.jsonl").records()
    expected = {f"{cell}-split-{split}" for cell in cells for split in splits}
    require(
        len(records) == len(expected) and {r["task_id"] for r in records} == expected,
        "startup runner did not record every selected unit",
    )
    for record in records:
        require(
            record.get("score_status") != "valid_scored"
            and record.get("score") is None
            and record.get("correct") is None
            and record.get("error", {}).get("error_type") == "StartupCheckComplete",
            "startup had an unexpected failure or was incorrectly scored",
        )
        reference = record["metadata"]["startup_only"]
        path = Path(reference["path"])
        require(sha(path) == reference["sha256"], "startup seal changed")
        seal = json.loads(path.read_text())
        public = seal["public"]
        cell, split = public["cell_line"], public["official_split"]
        frozen = archive.cells[cell]
        require(
            seal["status"] == "startup_only_unscored"
            and record["task_id"] == f"{cell}-split-{split}"
            and json.loads(record["problem"]) == public
            and public == archive.public(cell, split)
            and seal["deployment_sha256"] == archive.files["deployment"].sha256
            and list(seal["episodes"]) == [frozen.hallmarks[0]],
            "invalid startup cutoff",
        )
        hallmark = frozen.hallmarks[0]
        output = path.parent / "episodes" / hallmark
        require(
            sha(output / "episode.json") == seal["episodes"][hallmark],
            "startup episode seal changed",
        )
        read_episode(frozen, split, hallmark, output)
    return {
        "status": "startup_only_unscored",
        "units": len(records),
        "evidence": str(directory / "evaluation.jsonl"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument(
        "--cells",
        nargs="+",
        choices=("K562", "RPE1", "HepG2", "Jurkat"),
        default=["K562", "RPE1", "HepG2", "Jurkat"],
    )
    parser.add_argument("--splits", nargs="+", type=int, choices=(1, 2, 3), default=[1])
    parser.add_argument("--startup-only", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    require(not args.out.exists(), "use a fresh output directory")
    archive = Archive(args.manifest, args.manifest_sha256)
    runner = ad.runner(
        output_dir=str(args.out.resolve()),
        run_id="evaluation",
        max_concurrent=1,
        strict_report=not args.startup_only,
    )
    try:
        artifacts = runner.compute(
            data=ad.dataset(
                "retrospective_perturbhd",
                manifest=str(archive.path),
                sha256=args.manifest_sha256,
                cells=args.cells,
                splits=args.splits,
            ),
            agent=ad.agent(
                "apollo_bio_db_on",
                version=version("alphaapollo"),
                deployment=str(archive.deployment),
                sha256=archive.files["deployment"].sha256,
                output_root=str(args.out.resolve() / "apollo"),
                startup_only=args.startup_only,
            ),
            scorer=ad.scorer.create("retrospective_perturbhd"),
        )
    except RuntimeError as error:
        if not args.startup_only or not str(error).startswith(
            "Evaluation produced no valid scored results; evidence:"
        ):
            raise
        result = check_startup(archive, args.out.resolve(), args.cells, args.splits)
    else:
        require(
            not args.startup_only, "startup-only must never produce a completed score"
        )
        result = {"status": "complete", "evidence": str(artifacts.path)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
