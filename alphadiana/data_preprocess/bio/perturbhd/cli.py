"""Command-line composition for PerturbHD preparation and conformance."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from .conformance import (
    run_official_archive_conformance,
    write_conformance_report,
)
from .evaluator_image import build_evaluator_image
from .freeze import freeze_perturbhd
from .reconstruction import (
    REPRESENTATIVE_UNIT,
    run_all_unit_reconstruction,
    run_representative_reconstruction,
)
from .source_and_splits import (
    acquire_source,
    build_artifact_split_manifests,
    build_imported_split_manifests,
    verify_sources,
    write_json_atomic,
)
from .split_generation import generate_owned_split_manifests


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    acquire = commands.add_parser("acquire", help="download one content-pinned source")
    acquire.add_argument("--source", required=True)
    acquire.add_argument("--cache-root", type=Path, required=True)
    verify = commands.add_parser("verify", help="verify source identities and licenses")
    verify.add_argument("--cache-root", type=Path, required=True)
    verify.add_argument("--output-root", type=Path, required=True)
    verify.add_argument(
        "--scope",
        choices=("gate-a", "gate-b", "representative", "split-generation", "all"),
        default="all",
    )
    conform = commands.add_parser("conform", help="compare canonical metrics to official artifacts")
    conform.add_argument("--archive", type=Path, required=True)
    conform.add_argument("--output-root", type=Path, required=True)
    conform.add_argument("--strategy", choices=("tabpfn_100pcs",), default="tabpfn_100pcs")
    build = commands.add_parser("build", help="build canonical PerturbHD artifacts")
    build_commands = build.add_subparsers(dest="build_command", required=True)
    splits = build_commands.add_parser("splits", help="build 12 normalized split manifests")
    split_source = splits.add_mutually_exclusive_group(required=True)
    split_source.add_argument("--archive", type=Path)
    split_source.add_argument("--split-root", type=Path)
    splits.add_argument("--source-verification-report", type=Path)
    splits.add_argument("--reference-split-build", type=Path)
    splits.add_argument("--environment-digest")
    splits.add_argument("--output-root", type=Path, required=True)
    owned_splits = build_commands.add_parser(
        "owned-splits",
        help="generate content-bound official splits with cell-gears",
    )
    owned_splits.add_argument("--cache-root", type=Path, required=True)
    owned_splits.add_argument("--output-root", type=Path, required=True)
    unit = build_commands.add_parser("unit", help="reconstruct one raw evaluation unit")
    unit.add_argument("--unit", choices=(REPRESENTATIVE_UNIT,), required=True)
    unit.add_argument("--cache-root", type=Path, required=True)
    unit.add_argument("--split-build", type=Path, required=True)
    unit.add_argument("--conformance-report", type=Path, required=True)
    unit.add_argument("--archive", type=Path, required=True)
    unit.add_argument("--output-root", type=Path, required=True)
    all_units = build_commands.add_parser("all-units", help="reconstruct all twelve units")
    all_units.add_argument("--cache-root", type=Path, required=True)
    all_units.add_argument("--split-build", type=Path, required=True)
    all_units.add_argument("--conformance-report", type=Path, required=True)
    all_units.add_argument("--archive", type=Path, required=True)
    all_units.add_argument("--output-root", type=Path, required=True)
    image = build_commands.add_parser("image", help="build one protected evaluator image")
    image.add_argument("--unit-root", type=Path, required=True)
    image.add_argument("--base-image", required=True)
    image.add_argument("--base-image-license", required=True)
    image.add_argument("--image-name", required=True)
    image.add_argument("--output-root", type=Path, required=True)
    image.add_argument("--podman", default="podman")
    freeze = commands.add_parser("freeze", help="publish the final readiness decision")
    freeze.add_argument("--conformance-report", type=Path, required=True)
    freeze.add_argument("--split-build", type=Path, required=True)
    freeze.add_argument("--reconstruction-report", type=Path, required=True)
    freeze.add_argument("--scale-report", type=Path, required=True)
    freeze.add_argument("--units-root", type=Path, required=True)
    freeze.add_argument("--output-root", type=Path, required=True)
    freeze.add_argument("--next-owner", default="@ZYM66")
    args = parser.parse_args(argv)

    if args.command == "acquire":
        path = acquire_source(args.source, args.cache_root)
        print(json.dumps({"status": "verified", "path": str(path)}, sort_keys=True))
        return 0
    if args.command == "verify":
        report = verify_sources(args.cache_root, scope=args.scope)
        output = write_json_atomic(
            args.output_root / "reports" / "source-verification.json",
            report,
        )
        print(json.dumps({"status": report.status, "report": str(output)}, sort_keys=True))
        return {"passed": 0, "inconclusive": 2, "failed": 1}[report.status]
    if args.command == "conform":
        report = run_official_archive_conformance(args.archive)
        output = write_conformance_report(
            report,
            args.output_root / "reports" / "conformance-gate-a.json",
        )
        print(
            json.dumps(
                {
                    "status": report.status,
                    "report": str(output),
                    "report_digest": report.digest,
                },
                sort_keys=True,
            )
        )
        return 0 if report.status == "passed" else 1
    if args.command == "build" and args.build_command == "splits":
        if args.archive is not None:
            if (
                args.source_verification_report is not None
                or args.reference_split_build is not None
                or args.environment_digest is not None
            ):
                parser.error("official split evidence options require --split-root")
            report = build_artifact_split_manifests(args.archive, args.output_root)
        else:
            if (
                args.source_verification_report is None
                or args.reference_split_build is None
                or args.environment_digest is None
            ):
                parser.error("--split-root requires source, reference, and environment evidence")
            report = build_imported_split_manifests(
                args.split_root,
                args.source_verification_report,
                args.reference_split_build,
                args.output_root,
                environment_digest=args.environment_digest,
            )
        report_path = args.output_root / "split-build" / "reports" / "split-build.json"
        print(
            json.dumps(
                {
                    "status": report.status,
                    "manifests": len(report.manifests),
                    "report": str(report_path),
                },
                sort_keys=True,
            )
        )
        return {"passed": 0, "inconclusive": 2, "failed": 1}[report.status]
    if args.command == "build" and args.build_command == "owned-splits":
        report = generate_owned_split_manifests(
            args.cache_root,
            args.output_root,
        )
        report_path = args.output_root / "split-build" / "reports" / "split-build.json"
        print(
            json.dumps(
                {
                    "status": report.status,
                    "manifests": len(report.manifests),
                    "report": str(report_path),
                },
                sort_keys=True,
            )
        )
        return {"passed": 0, "inconclusive": 2, "failed": 1}[report.status]
    if args.command == "build" and args.build_command == "unit":
        report = run_representative_reconstruction(
            cache_root=args.cache_root,
            split_build=args.split_build,
            conformance_report=args.conformance_report,
            archive=args.archive,
            output_root=args.output_root,
        )
        report_path = args.output_root / "reconstruction" / "reports" / "reconstruction-gate-b.json"
        print(
            json.dumps(
                {
                    "status": report.status,
                    "report": str(report_path),
                    "digest": report.digest,
                },
                sort_keys=True,
            )
        )
        return {"passed": 0, "inconclusive": 2, "failed": 1}[report.status]
    if args.command == "build" and args.build_command == "all-units":
        report = run_all_unit_reconstruction(
            cache_root=args.cache_root,
            split_build=args.split_build,
            conformance_report=args.conformance_report,
            archive=args.archive,
            output_root=args.output_root,
        )
        print(json.dumps({"status": report.status, "digest": report.digest}, sort_keys=True))
        return {"passed": 0, "inconclusive": 2, "failed": 1}[report.status]
    if args.command == "build" and args.build_command == "image":
        report = build_evaluator_image(
            args.unit_root,
            base_image=args.base_image,
            base_image_license_id=args.base_image_license,
            image_name=args.image_name,
            output_root=args.output_root,
            podman=args.podman,
        )
        print(json.dumps({"status": report.status, "digest": report.digest}, sort_keys=True))
        return {"passed": 0, "inconclusive": 2, "failed": 1}[report.status]
    if args.command == "freeze":
        decision = freeze_perturbhd(
            conformance_report=args.conformance_report,
            split_build=args.split_build,
            reconstruction_report=args.reconstruction_report,
            scale_report=args.scale_report,
            units_root=args.units_root,
            output_root=args.output_root,
            next_owner=args.next_owner,
        )
        print(
            json.dumps(
                {"status": decision.status, "decision_digest": decision.digest},
                sort_keys=True,
            )
        )
        return {"Ready": 0, "Inconclusive": 2, "Not ready": 1}[decision.status]
    raise AssertionError(f"unhandled command {args.command}")
