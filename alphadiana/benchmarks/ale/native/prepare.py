"""Compile unchanged official ahc027 Rust tools with an explicitly selected Cargo."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .profile import ARCHIVE_SHA256, PROFILE, file_digest, regular_file


def prepare(archive, cargo, output):
    archive = regular_file(str(archive), "archive")
    cargo = regular_file(str(cargo), "cargo")
    output = Path(output).resolve()
    if file_digest(archive) != ARCHIVE_SHA256:
        raise ValueError("Official ahc027 archive digest mismatch")
    if output.exists():
        raise ValueError("Native ALE preparation requires a fresh output directory")
    output.mkdir(mode=0o700, parents=True)
    with tempfile.TemporaryDirectory(prefix="ale-build-", dir=output) as directory:
        root = Path(directory)
        with zipfile.ZipFile(archive) as bundle:
            # The entire archive is pinned before extracting its known tool prefix.
            prefix = "ahc027//tools/"
            for name in bundle.namelist():
                if not name.startswith(prefix) or name.endswith("/"):
                    continue
                relative = Path(name[len(prefix) :])
                if relative.is_absolute() or ".." in relative.parts:
                    raise ValueError("Unsafe official tool member")
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(bundle.read(name))
        source = {
            str(p.relative_to(root)): file_digest(p)
            for p in root.rglob("*")
            if p.is_file()
        }
        env = os.environ.copy()
        env["PATH"] = str(cargo.parent) + os.pathsep + env.get("PATH", "")
        with (output / "build.log").open("w") as stream:
            subprocess.run(
                [str(cargo), "build", "--release", "--locked"],
                cwd=root,
                env=env,
                check=True,
                timeout=300,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        binaries = {}
        for name in ("gen", "tester", "vis"):
            path = output / name
            shutil.copy2(root / "target/release" / name, path)
            binaries[name] = file_digest(path)
        receipt = {
            "profile": PROFILE,
            "archive_sha256": ARCHIVE_SHA256,
            "sources": source,
            "binaries": binaries,
            "cargo": subprocess.check_output(
                [str(cargo), "--version"], env=env, text=True
            ).strip(),
            "rustc": subprocess.check_output(
                [str(cargo.parent / "rustc"), "--version"], env=env, text=True
            ).strip(),
        }
    path = output / "receipt.json"
    path.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    return {"tools_receipt": str(path), "tools_receipt_sha256": file_digest(path)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--cargo", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.archive, args.cargo, args.output), indent=2))
