"""CPU-only inventory of official FlashInfer definitions and workload traces.

Never reads the upstream solutions/ or traces/ directories. Eligibility is an
explicit, pre-generation review covering every workload of each definition.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path, PureWindowsPath

FLASHINFER_REVISION = "15618a67e8d7b7f49ca61b5ba3b9f26a876d0bee"
SCHEMA_VERSION = 2


def digest(value: object) -> str:
    # Input/output mapping order is part of the official function signature.
    # Sorting those keys would allow an interface change with the same digest.
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def local_path(root: Path, relative: str) -> Path:
    path = Path(relative)
    if (
        not relative
        or path.is_absolute()
        or PureWindowsPath(relative).drive
        or ".." in path.parts
        or ".." in PureWindowsPath(relative).parts
    ):
        raise ValueError(f"Unsafe dataset path: {relative!r}")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"Dataset path escapes root: {relative!r}")
    return resolved


def _file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(root: Path, blob_digests: dict | None = None) -> dict:
    """Read all definitions/workloads, fail on orphan/duplicate/malformed input."""
    root = root.resolve()
    blob_digests = blob_digests or {}
    for relative, sha in blob_digests.items():
        local_path(root, relative)
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError(f"Invalid pinned blob SHA256: {relative}")
    definitions, workloads, files = {}, {}, {}
    for path in sorted((root / "definitions").rglob("*.json")):
        relative = path.relative_to(root).as_posix()
        path = local_path(root, relative)
        definition = json.loads(path.read_text(encoding="utf-8"))
        name = definition.get("name")
        if not isinstance(name, str) or not name or name in definitions:
            raise ValueError(f"Missing or duplicate definition name: {relative}")
        for key in ("op_type", "axes", "inputs", "outputs"):
            if key not in definition:
                raise ValueError(f"Definition {name} missing {key}")
        definitions[name] = definition
        workloads[name] = []
        files[relative] = _file_digest(path)
    if not definitions:
        raise ValueError("No FlashInfer definitions found")
    seen = set()
    for path in sorted((root / "workloads").rglob("*.jsonl")):
        relative = path.relative_to(root).as_posix()
        path = local_path(root, relative)
        files[relative] = _file_digest(path)
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            trace = json.loads(line)
            name = trace.get("definition")
            if (
                name not in definitions
                or trace.get("solution") is not None
                or trace.get("evaluation") is not None
            ):
                raise ValueError(f"Not an owned workload-only trace: {relative}")
            workload = trace["workload"]
            uid = workload.get("uuid")
            if not isinstance(uid, str) or not uid or (name, uid) in seen:
                raise ValueError(f"Missing or duplicate workload UUID in {name}")
            seen.add((name, uid))
            workloads[name].append(trace)
            for descriptor in workload["inputs"].values():
                if descriptor.get("type") == "safetensors":
                    blob = descriptor["path"]
                    if blob not in files:
                        path = local_path(root, blob)
                        expected = blob_digests.get(blob)
                        actual = _file_digest(path) if path.exists() else None
                        if expected is not None and actual not in (None, expected):
                            raise ValueError(f"Pinned blob digest mismatch: {blob}")
                        if actual is None and expected is None:
                            raise FileNotFoundError(path)
                        files[blob] = actual or expected
    return {"definitions": definitions, "workloads": workloads, "files": files}


def build_manifest(
    root: Path,
    *,
    dataset_revision: str,
    target_gpu: str,
    decisions: dict | None = None,
    blob_digests: dict | None = None,
) -> dict:
    """Unreviewed is deliberately not eligible. Exclusions require evidence."""
    if not dataset_revision.strip() or not target_gpu.strip():
        raise ValueError("Pin dataset_revision and target_gpu before generation")
    data = inventory(root, blob_digests)
    decisions = decisions or {}
    if set(decisions) - set(data["definitions"]):
        raise ValueError("Eligibility contains unknown definitions")
    eligibility = {}
    for name in data["definitions"]:
        review = decisions.get(
            name, {"status": "unreviewed", "reason": "Hardware review pending"}
        )
        if (
            review.get("status")
            not in {
                "eligible",
                "excluded",
                "dataset_gap",
                "integration_gap",
                "unreviewed",
            }
            or not review.get("reason", "").strip()
        ):
            raise ValueError(f"Invalid eligibility review for {name}")
        if review["status"] == "eligible" and not data["workloads"][name]:
            raise ValueError(f"Eligible definition {name} has no workloads")
        missing_reference = not data["definitions"][name].get("reference", "").strip()
        if review["status"] == "eligible" and missing_reference:
            raise ValueError(f"Eligible definition {name} has no reference")
        if (
            review["status"] == "dataset_gap"
            and data["workloads"][name]
            and not missing_reference
        ):
            raise ValueError(f"Definition {name} has no observed dataset gap")
        eligibility[name] = {"status": review["status"], "reason": review["reason"]}
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "benchmark_revision": FLASHINFER_REVISION,
        "dataset_revision": dataset_revision,
        "target_gpu": target_gpu,
        "eligibility": eligibility,
        "blob_digests": blob_digests or {},
        **data,
    }
    manifest["manifest_sha256"] = digest(manifest)
    return manifest


def read_manifest(path: Path, root: Path | None = None) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    payload = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if manifest.get("manifest_sha256") != digest(payload):
        raise ValueError("FlashInfer manifest digest mismatch")
    if (
        manifest.get("schema_version") != SCHEMA_VERSION
        or manifest.get("benchmark_revision") != FLASHINFER_REVISION
    ):
        raise ValueError("Unsupported FlashInfer manifest/source revision")
    if root is not None:
        # Re-inventory also detects new files/workloads; a stale manifest cannot
        # silently shrink the full supported-set denominator.
        rebuilt = build_manifest(
            root,
            dataset_revision=manifest["dataset_revision"],
            target_gpu=manifest["target_gpu"],
            decisions=manifest["eligibility"],
            blob_digests=manifest.get("blob_digests"),
        )
        if rebuilt != manifest:
            raise ValueError("Dataset or eligibility changed since inventory")
    return manifest


def select_definitions(
    manifest: dict, stage: str, definitions: list[str] | None = None
) -> list[str]:
    reviews = manifest["eligibility"]
    if stage == "selected":
        # An explicit subset claims nothing about unselected definitions, so their
        # review state does not block it; every selected one must be eligible.
        if (
            not isinstance(definitions, list)
            or not definitions
            or not all(isinstance(name, str) for name in definitions)
            or len(set(definitions)) != len(definitions)
        ):
            raise ValueError("stage selected requires distinct definition names")
        for name in definitions:
            if reviews.get(name, {}).get("status") != "eligible":
                raise ValueError(f"Selected definition is not eligible: {name}")
        return list(definitions)
    if definitions is not None:
        raise ValueError("definitions are accepted only with stage selected")
    unresolved = [
        name
        for name, r in reviews.items()
        if r["status"] in {"unreviewed", "integration_gap"}
    ]
    if unresolved:
        raise ValueError(
            f"Eligibility/integration review incomplete: {', '.join(sorted(unresolved))}"
        )
    # Full means every supported definition. Verified upstream data gaps remain
    # in the frozen inventory/report, but cannot acquire workloads by waiting.
    # Unreviewed hardware and missing adapter support still block selection.
    eligible = sorted(name for name, r in reviews.items() if r["status"] == "eligible")
    if stage == "full":
        if not eligible:
            raise ValueError("No eligible definitions")
        return eligible
    if stage != "smoke10":
        raise ValueError("stage must be smoke10, full or selected")
    if len(eligible) < 10:
        raise ValueError("smoke10 requires at least 10 eligible definitions")
    groups = {}
    for name in eligible:
        groups.setdefault(manifest["definitions"][name]["op_type"], []).append(name)
    selected = []
    while len(selected) < 10:
        for op_type in sorted(groups):
            if groups[op_type] and len(selected) < 10:
                selected.append(groups[op_type].pop(0))
    return selected


def verify_selected_blobs(root: Path, manifest: dict, names: list[str]) -> None:
    """Pinned remote hashes permit inventory, never execution with missing inputs."""
    checked = set()
    for name in names:
        for trace in manifest["workloads"][name]:
            for descriptor in trace["workload"]["inputs"].values():
                if descriptor.get("type") != "safetensors":
                    continue
                relative = descriptor["path"]
                if relative not in checked:
                    if (
                        _file_digest(local_path(root, relative))
                        != manifest["files"][relative]
                    ):
                        raise ValueError(f"Selected workload blob changed: {relative}")
                    checked.add(relative)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dataset-revision", required=True)
    parser.add_argument("--target-gpu", required=True)
    parser.add_argument("--decisions", type=Path)
    parser.add_argument(
        "--blob-digests",
        type=Path,
        help="SHA256 map from the pinned dataset source; selected inputs must exist",
    )
    args = parser.parse_args()
    decisions = (
        json.loads(args.decisions.read_text(encoding="utf-8"))
        if args.decisions
        else None
    )
    result = build_manifest(
        args.root,
        dataset_revision=args.dataset_revision,
        target_gpu=args.target_gpu,
        decisions=decisions,
        blob_digests=json.loads(args.blob_digests.read_text(encoding="utf-8"))
        if args.blob_digests
        else None,
    )
    # A manifest is an immutable run input; choose a new output for revisions.
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
