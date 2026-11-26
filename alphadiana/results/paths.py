"""Canonical relative names for result files."""

from pathlib import Path


def normalize_evaluation_run_id(run_id: str) -> str:
    """Use the same file name for an evaluation run and its job receipt."""
    return run_id.replace("/", "_")


def relative_result_path(name: str, *, label: str) -> Path:
    """Keep hierarchical names without allowing ambiguous path components."""
    if not isinstance(name, str) or not name.strip() or "\0" in name:
        raise ValueError(f"{label} must be a non-empty relative path")
    if any(part in {"", ".", ".."} for part in name.split("/")):
        raise ValueError(f"{label} must be a canonical relative path")
    return Path(name)


def checked_result_path(root: Path, relative: Path) -> Path:
    """Reject existing links anywhere below an authorized result root."""
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("Result destination must stay within its authorized directory")
    path = root
    for component in relative.parts:
        path /= component
        if path.is_symlink():
            raise ValueError("Result destination must not use symbolic links")
    return path


def checked_result_file(root: Path, relative: Path) -> Path:
    """Check that a file destination and its parents have compatible types."""
    target = checked_result_path(root, relative)
    if target.exists() and not target.is_file():
        raise ValueError("Result file conflicts with an existing non-file destination")
    if any(
        parent.exists() and not parent.is_dir()
        for parent in target.parents
        if parent != root and parent.is_relative_to(root)
    ):
        raise ValueError("Result file conflicts with an existing non-directory parent")
    return target


def require_active_run(root: Path, run_id: str) -> None:
    """Refuse publication/read after an explicitly admitted native tombstone."""
    import json
    import sqlite3
    from contextlib import closing

    database = checked_result_file(root, Path(".research-workspace/review.sqlite3"))
    if not database.is_file():
        return
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        if (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='objects'"
            ).fetchone()
            is None
        ):
            return
        row = db.execute(
            "SELECT body FROM objects WHERE kind='tombstone' AND id=? ORDER BY version DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        if row is not None:
            state = json.loads(row[0]).get("state")
            if state not in {"deleting", "deleted"}:
                raise ValueError("unsupported native run lifecycle state")
            raise FileNotFoundError(
                "Run was deleted or is pending deletion; choose a new run identity"
            )
