"""Pinned official CALVIN source discovery and provenance checks.

CALVIN is two repositories, not one. ``mees/calvin`` owns the benchmark, the
evaluation protocol, the task oracle configuration, and the language
annotations; ``mees/calvin_env`` owns the simulator. ``calvin`` vendors
``calvin_env`` as its own gitlink, but that gitlink is stale, so AlphaApollo
pins the two independently and refuses to let the vendored one resolve.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import alphadiana

# ``mees/calvin`` at branch ``main`` on 2025-09-08. Owns get_sequences, the
# validation annotations, and new_playtable_tasks.yaml.
PINNED_CALVIN_REVISION = "fa03f01f19c65920e18cf37398a9ce859274af76"
# ``mees/calvin_env`` at branch ``main`` on 2022-12-23. Seven commits ahead of
# the gitlink recorded inside ``calvin`` (1431a46, 2022-04-29), four of which
# change rollout behaviour. See robotics/UPSTREAM.md for the decision record.
PINNED_CALVIN_ENV_REVISION = "797142c588c21e76717268b7b430958dbd13bf48"
# The gitlink ``calvin`` itself records. Never initialized on purpose: an
# initialized copy would put a second, older simulator on the import path.
VENDORED_CALVIN_ENV_REVISION = "1431a46bd36bde5903fb6345e68b5ccc30def666"

_REPOSITORY_ROOT = Path(alphadiana.__file__).resolve().parent.parent
CALVIN_ROOT = _REPOSITORY_ROOT / "third_party" / "calvin"
CALVIN_ENV_ROOT = _REPOSITORY_ROOT / "third_party" / "calvin_env"

_LOAD_AFFECTING_SUFFIXES = frozenset({".py", ".pyi", ".so", ".pyd", ".dylib", ".pth"})


@dataclass(frozen=True, slots=True)
class CalvinSource:
    """Both verified checkouts and the revisions actually found on disk."""

    calvin_root: Path
    calvin_revision: str
    calvin_env_root: Path
    calvin_env_revision: str

    @property
    def environment_version(self) -> str:
        """Return the runtime label naming both pins.

        A CALVIN result is only interpretable against the pair. Reporting one
        revision would hide exactly the divergence documented in UPSTREAM.md.
        """

        return f"calvin-{self.calvin_revision}+calvin_env-{self.calvin_env_revision}"


def _git_output(repo_root: Path, *arguments: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), *arguments],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        stderr = getattr(exc, "stderr", b"")
        detail = os.fsdecode(stderr).strip() if stderr else str(exc)
        raise RuntimeError(
            f"could not inspect the pinned CALVIN submodule at {repo_root} with Git: {detail}"
        ) from exc
    return result.stdout


def _verify_source_tree(root: Path, *, name: str, package_relative: Path) -> None:
    """Require tracked bytes from HEAD for everything that can affect a build."""

    index_entries = _git_output(root, "ls-files", "-v", "-z").split(b"\0")
    for entry in (item for item in index_entries if item):
        marker = chr(entry[0])
        if marker == "S" or marker.islower():
            raise RuntimeError(
                f"third_party/{name} uses assume-unchanged or skip-worktree flags; "
                "cannot verify the pinned source"
            )

    status = _git_output(
        root,
        "status",
        "--porcelain=v1",
        "--untracked-files=no",
        "--ignore-submodules=dirty",
        "-z",
    )
    if status:
        raise RuntimeError(
            f"third_party/{name} has tracked changes; preparation requires content "
            "matching the pinned commit"
        )

    for ignored_arguments in ((), ("--ignored",)):
        extras = _git_output(
            root,
            "ls-files",
            "--others",
            *ignored_arguments,
            "--exclude-standard",
            "-z",
            "--",
            str(package_relative),
        )
        for raw_relative in (item for item in extras.split(b"\0") if item):
            relative = Path(os.fsdecode(raw_relative))
            if relative.suffix == ".pyc" and "__pycache__" in relative.parts:
                continue
            if relative.suffix.lower() not in _LOAD_AFFECTING_SUFFIXES:
                continue
            raise RuntimeError(
                f"third_party/{name} contains an untracked or ignored file that can affect "
                f"dataset preparation: {relative}"
            )


def _require_revision(root: Path, *, name: str, expected: str) -> str:
    if not (root / ".git").exists():
        raise RuntimeError(
            f"the pinned {name} submodule is not initialized; run "
            f"`git submodule update --init --depth 1 third_party/{name}`"
        )
    revision = os.fsdecode(_git_output(root, "rev-parse", "--verify", "HEAD^{commit}")).strip()
    if revision != expected:
        raise RuntimeError(
            f"third_party/{name} is at revision {revision!r}, expected {expected!r}; run "
            f"`git submodule update --init --checkout third_party/{name}`"
        )
    return revision


def _refuse_vendored_simulator(calvin_root: Path) -> None:
    """Refuse a populated ``calvin/calvin_env`` working tree.

    ``calvin``'s own gitlink is seven commits behind ``calvin_env`` main and is
    missing four rollout-affecting fixes. The documented upstream Quick Start
    (``git clone --recurse-submodules``) lands on it. If it is checked out here
    it becomes importable, and which simulator a run used stops being decidable
    from the recorded pins.
    """

    vendored = calvin_root / "calvin_env"
    if not vendored.is_dir():
        return
    if any(entry.name not in {".", ".."} for entry in vendored.iterdir()):
        raise RuntimeError(
            "third_party/calvin/calvin_env is checked out, but AlphaApollo pins the "
            f"simulator separately at third_party/calvin_env ({PINNED_CALVIN_ENV_REVISION}). "
            f"The vendored gitlink is the stale {VENDORED_CALVIN_ENV_REVISION}; leaving it "
            "populated puts a second simulator on the import path. Run "
            "`git -C third_party/calvin submodule deinit -f calvin_env`."
        )


def require_pinned_source() -> CalvinSource:
    """Return both initialized, clean official submodules and their revisions."""

    calvin_root = CALVIN_ROOT.resolve()
    calvin_env_root = CALVIN_ENV_ROOT.resolve()

    required = (
        calvin_root / "calvin_models" / "calvin_agent" / "evaluation",
        calvin_root / "calvin_models" / "conf" / "annotations",
        calvin_root / "calvin_models" / "conf" / "callbacks" / "rollout" / "tasks",
    )
    if any(not path.is_dir() for path in required):
        raise RuntimeError(
            "the pinned CALVIN submodule is missing the evaluation protocol or its "
            "configuration; run `git submodule update --init --depth 1 third_party/calvin`"
        )
    if not (calvin_env_root / "calvin_env" / "envs").is_dir():
        raise RuntimeError(
            "the pinned calvin_env submodule is missing its environment package; run "
            "`git submodule update --init --depth 1 third_party/calvin_env`"
        )

    calvin_revision = _require_revision(
        calvin_root,
        name="calvin",
        expected=PINNED_CALVIN_REVISION,
    )
    calvin_env_revision = _require_revision(
        calvin_env_root,
        name="calvin_env",
        expected=PINNED_CALVIN_ENV_REVISION,
    )
    _refuse_vendored_simulator(calvin_root)
    _verify_source_tree(
        calvin_root,
        name="calvin",
        package_relative=Path("calvin_models"),
    )
    _verify_source_tree(
        calvin_env_root,
        name="calvin_env",
        package_relative=Path("calvin_env"),
    )
    return CalvinSource(
        calvin_root=calvin_root,
        calvin_revision=calvin_revision,
        calvin_env_root=calvin_env_root,
        calvin_env_revision=calvin_env_revision,
    )
