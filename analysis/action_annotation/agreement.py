#!/usr/bin/env python3
"""Describe six-class agreement on the frozen audit; never pool blind and verify.

No population weights or trajectory IDs exist in the UI database. Results are
descriptive for this selected set; no population CI, p-value, or causal anchoring
effect is inferred. Human labels join only after machine execution completes.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import io
from itertools import combinations
import json
import os
from pathlib import Path
import sys

from audit import (
    LABELS,
    accepted_response,
    checked_manifest,
    json_bytes,
    load_json,
    status,
    write_new,
)


def metrics(pairs: list[tuple[str, str]]) -> dict:
    """First label is the reference. Undefined rates are None, never perfect."""
    n = len(pairs)
    confusion = [
        [sum(a == ref and b == pred for a, b in pairs) for pred in LABELS]
        for ref in LABELS
    ]
    agreement = sum(a == b for a, b in pairs) / n if n else None
    detail = {}
    for i, label in enumerate(LABELS):
        tp = confusion[i][i]
        support = sum(confusion[i])
        predicted = sum(row[i] for row in confusion)
        fp, fn = predicted - tp, support - tp
        detail[label] = {
            "support": support,
            "predicted": predicted,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": tp / predicted if predicted else None,
            "recall": tp / support if support else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        }
    expected = (
        sum(sum(confusion[i]) * sum(row[i] for row in confusion) for i in range(6))
        / (n * n)
        if n
        else None
    )
    return {
        "n": n,
        "agreement": agreement,
        "cohen_kappa": (agreement - expected) / (1 - expected)
        if expected is not None and expected < 1
        else None,
        "macro_f1_six_classes_zero_for_absent": sum(
            r["f1"] or 0 for r in detail.values()
        )
        / 6
        if n
        else None,
        "labels": list(LABELS),
        "confusion_reference_rows_prediction_columns": confusion,
        "per_class": detail,
    }


def summarize(snapshot: dict, predictions: dict[str, str]) -> dict:
    items = {r["item_id"] for r in snapshot["items"]}
    if set(predictions) != items or any(x not in LABELS for x in predictions.values()):
        raise ValueError("All assigned machine labels are required for analysis")
    raters = sorted(r["annotator_id"] for r in snapshot["annotators"])
    aliases = {r: f"Human {i + 1}" for i, r in enumerate(raters)}
    blind = {r["item_id"] for r in snapshot["blind_set"]}
    old = {r["item_id"]: r["action_pred"] for r in snapshot["gold_hidden"]}
    records = {
        (r["annotator_id"], r["item_id"]): r
        for r in snapshot["annotations"]
        if r["label"] in LABELS
    }
    report = {
        "scope": "Development-set calibration on the selected fixed-span human audit",
        "primary_phase": "blind",
        "secondary_phase": "verify (legacy machine label was shown)",
        "annotator_aliases_private": aliases,
        "phases": {},
        "statistical_limits": [
            "No pooling of blind and verify or binary collapse of six categories.",
            "Missing human responses are not labels; uncertain choices remain in primary descriptive counts.",
            "Six-class macro-F1 uses zero for classes absent from both reference and prediction; per-class undefined rates are null.",
            "Unknown population inclusion probabilities and source-trajectory IDs: no population weights, confidence intervals or p-values.",
            "Verify-minus-blind is not a causal anchoring estimate: the item sets differ.",
            "The v2 prompt restores human category precedence for evidenced overlaps.",
            "The v2 strategy was developed using this audit: alignment is not independent validation.",
            "This measures fixed-span classification, not natural-step segmentation or full-trajectory performance.",
        ],
    }
    for phase, phase_ids in (("blind", blind), ("verify", items - blind)):
        phase_result = {
            "assigned_items": len(phase_ids),
            "completed_human_records": 0,
            "uncertain_human_records": 0,
            "references": {},
            "human_pairs": {},
        }
        for rater in raters:
            available = [i for i in sorted(phase_ids) if (rater, i) in records]
            certain = [i for i in available if not records[rater, i]["uncertain"]]
            phase_result["completed_human_records"] += len(available)
            phase_result["uncertain_human_records"] += len(available) - len(certain)
            phase_result["references"][aliases[rater]] = {
                "missing": len(phase_ids) - len(available),
                "new_machine": metrics(
                    [(records[rater, i]["label"], predictions[i]) for i in available]
                ),
                "legacy_machine_same_items": metrics(
                    [(records[rater, i]["label"], old[i]) for i in available]
                ),
                "new_machine_certain_only": metrics(
                    [(records[rater, i]["label"], predictions[i]) for i in certain]
                ),
            }
        for a, b in combinations(raters, 2):
            available = [
                i for i in sorted(phase_ids) if (a, i) in records and (b, i) in records
            ]
            phase_result["human_pairs"][f"{aliases[a]} / {aliases[b]}"] = metrics(
                [(records[a, i]["label"], records[b, i]["label"]) for i in available]
            )
        majority = {}
        tied = []
        insufficient = []
        for item_id in sorted(phase_ids):
            labels = [
                records[r, item_id]["label"] for r in raters if (r, item_id) in records
            ]
            if len(labels) < 2:
                insufficient.append(item_id)
                continue
            label, votes = Counter(labels).most_common(1)[0]
            if votes > len(labels) / 2:
                majority[item_id] = label
            else:
                tied.append(item_id)
        phase_result["majority_available_raters_minimum_two"] = {
            "new_machine": metrics([(majority[i], predictions[i]) for i in majority]),
            "legacy_machine_same_items": metrics(
                [(majority[i], old[i]) for i in majority]
            ),
            "tie_item_ids": tied,
            "insufficient_raters_item_ids": insufficient,
            "reference_labels": majority,
        }
        report["phases"][phase] = phase_result
    return report


def analyze(root: Path, output: Path, reuse_existing: bool = False) -> dict:
    manifest = checked_manifest(root)
    if not status(root)["complete"]:
        raise ValueError(
            "Machine run incomplete; use audit.py status, do not report partial alignment"
        )
    predictions = {
        i: accepted_response(root, i, manifest) for i in manifest["item_ids"]
    }
    snapshot = load_json(root / "reference.json")
    report = summarize(snapshot, predictions)
    report["source_snapshot_sha256"] = manifest["source_snapshot_sha256"]
    old = {r["item_id"]: r["action_pred"] for r in snapshot["gold_hidden"]}
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "item_id",
                "annotator",
                "phase",
                "human_label",
                "uncertain",
                "legacy_machine",
                "new_machine",
                "agrees",
            ],
        )
        writer.writeheader()
        for row in snapshot["annotations"]:
            if row["label"] not in LABELS:
                continue
            writer.writerow(
                {
                    "item_id": row["item_id"],
                    "annotator": report["annotator_aliases_private"][
                        row["annotator_id"]
                    ],
                    "phase": row["mode"],
                    "human_label": row["label"],
                    "uncertain": row["uncertain"],
                    "legacy_machine": old[row["item_id"]],
                    "new_machine": predictions[row["item_id"]],
                    "agrees": row["label"] == predictions[row["item_id"]],
                }
            )
        paired_csv = stream.getvalue().encode()
    lines = [
        "# Fixed-span human alignment",
        "",
        report["scope"],
        "",
        "Blind is the primary historical UI phase; verify is secondary and machine-assisted.",
        "",
        "| Phase | Human reference | Paired items | New agreement | Legacy agreement | New macro-F1 (six classes) |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]

    def display(value):
        return "N/A" if value is None else f"{value:.3f}"

    for phase, data in report["phases"].items():
        for name, values in data["references"].items():
            new, old_values = values["new_machine"], values["legacy_machine_same_items"]
            lines.append(
                f"| {phase} | {name} | {new['n']} | {display(new['agreement'])} | {display(old_values['agreement'])} | {display(new['macro_f1_six_classes_zero_for_absent'])} |"
            )
    lines += ["", "## Interpretation limits", ""] + [
        "- " + s for s in report["statistical_limits"]
    ]
    lines += [
        "",
        "See summary.json for human–human agreement, per-class/confusion counts, ties and missingness; paired.csv preserves every comparison.",
        "",
    ]
    files = {
        "summary.json": json_bytes(report),
        "paired.csv": paired_csv,
        "summary.md": "\n".join(lines).encode(),
    }
    if output.exists() and reuse_existing:
        for name, value in files.items():
            if not (output / name).is_file() or (output / name).read_bytes() != value:
                raise ValueError(
                    "Existing analysis is incomplete or changed; use a new output directory"
                )
    else:
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name, value in files.items():
            write_new(output / name, value)
    return report


def main() -> int:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reuse-existing", action="store_true")
    args = parser.parse_args()
    try:
        report = analyze(args.run.resolve(), args.output.resolve(), args.reuse_existing)
        print(
            json.dumps({"phases": list(report["phases"]), "output": str(args.output)})
        )
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
