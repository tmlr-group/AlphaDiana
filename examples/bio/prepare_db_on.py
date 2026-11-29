"""Bind the retained four-cell retrospective scoring archive to an Apollo deployment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from alphaapollo.domains.bio.db_on.inputs import sha
from alphadiana.benchmarks.retrospective_perturbhd.inputs import Archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = args.archive_root.resolve()
    upstream = root / "bio-benchmark-archive/k562-2026-11-21/few-shot"

    def pinned(path):
        return {"path": str(path.resolve()), "sha256": sha(path)}

    manifest = {
        "version": 1,
        "role": "retrospective_previously_evaluated",
        "deployment": pinned(args.deployment),
        "common_axis": pinned(
            root / "perturbhd-four-cell-db-on.VzE7jbtn/common-axes.json"
        ),
        "metric_source": pinned(upstream / "code/upstream/perturb_hd/hit_discovery.py"),
        "labels_archive": pinned(upstream / "inputs/analysis-data.zip"),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(manifest, stream, indent=2)
        stream.write("\n")
    Archive(args.out, sha(args.out))
    print(json.dumps({"manifest": str(args.out.resolve()), "sha256": sha(args.out)}))


if __name__ == "__main__":
    main()
