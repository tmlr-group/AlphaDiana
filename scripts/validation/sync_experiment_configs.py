"""Synchronize the published experiment YAML paths from configs/experiments."""

import argparse
from pathlib import Path, PurePosixPath
from stat import S_IMODE
from tempfile import TemporaryDirectory

LEGACY_FAMILIES = {
    "flashinfer_bench": "flashinfer_bench",
    "gears": "bio",
    "macro_runs": "macro_runs",
    "micro_runs": "micro_runs",
    "robotics": "robotics",
}


def _has_symlink(configs: Path, relative: PurePosixPath) -> bool:
    return any((configs / part).is_symlink() for part in (relative, *relative.parents))


def sync_experiment_configs(repo: Path, *, write: bool) -> None:
    configs = repo / "configs"
    manifest = configs / "legacy_experiment_paths.txt"
    legacy_paths = set()
    updates = {}
    problems = []
    for name in manifest.read_text(encoding="utf-8").splitlines():
        legacy = PurePosixPath(name)
        if (
            not legacy.parts
            or legacy.parts[0] not in LEGACY_FAMILIES
            or legacy.suffix != ".yaml"
            or ".." in legacy.parts
            or "\\" in name
            or name != legacy.as_posix()
            or legacy in legacy_paths
        ):
            raise ValueError(f"Invalid or duplicate path in {manifest.name}: {name!r}")
        legacy_paths.add(legacy)
        canonical = PurePosixPath(
            "experiments", LEGACY_FAMILIES[legacy.parts[0]], *legacy.parts[1:]
        )
        source, destination = configs / canonical, configs / legacy
        if _has_symlink(configs, canonical) or not source.is_file():
            problems.append(f"Expected a regular canonical file: {source.relative_to(repo)}")
            continue
        if _has_symlink(configs, legacy) or (destination.exists() and not destination.is_file()):
            problems.append(f"Expected a regular compatibility file: {destination.relative_to(repo)}")
            continue
        content = source.read_bytes()
        if not destination.is_file() or destination.read_bytes() != content:
            updates[destination] = content

    actual_legacy_paths = {
        PurePosixPath(path.relative_to(configs).as_posix())
        for family in LEGACY_FAMILIES
        for path in (configs / family).rglob("*.yaml")
    }
    for path in sorted(actual_legacy_paths - legacy_paths):
        problems.append(f"Unlisted compatibility path: configs/{path.as_posix()}")

    if not write:
        problems.extend(
            f"Missing or out of date: {path.relative_to(repo)}" for path in updates
        )
    if problems:
        raise ValueError("\n".join(problems))
    for path, content in updates.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as temporary:
            staged = Path(temporary) / "content"
            staged.write_bytes(content)
            if path.is_file():
                staged.chmod(S_IMODE(path.stat().st_mode))
            staged.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="report missing or changed copies")
    mode.add_argument("--write", action="store_true", help="refresh copies from canonical files")
    args = parser.parse_args()

    try:
        sync_experiment_configs(Path(__file__).resolve().parents[2], write=args.write)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
