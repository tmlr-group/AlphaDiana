"""Validate, resolve and prepare pinned EvoX catalogs without executing their code.

Catalogs are evaluator-owned bindings, not candidate configuration. Asset paths
are relative to the catalog file, never the caller's current directory.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

CANDIDATE_INPUT_CONTRACT = (
    "Candidate functions receive call-by-value snapshots of their public arguments. "
    "The verifier retains immutable original inputs. In-place changes reach verification "
    "only through explicit returned values; return every required array, tensor, table "
    "or topology. PRISM placement returns references to original input Models; changing "
    "a Model's model_size, req_rate, slo or other input fields cannot change verification. "
    "This is an isolated adapter protocol, not identical to unrestricted in-process execution."
)
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_AUTHORITIES = {"search", "promotion", "final_held_out"}


_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")


def _canonical_bytes(value):
    """Snapshot JSON-shaped mappings, including immutable consumer mappings."""

    def plain(item):
        if isinstance(item, Mapping):
            if any(not isinstance(key, str) for key in item):
                raise ValueError("Native task object keys must be strings")
            return {key: plain(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [plain(child) for child in item]
        return item

    return json.dumps(
        plain(value), sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _git(root: Path, *arguments: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), *arguments],
        text=True,
        stderr=subprocess.STDOUT,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    ).strip()


def _verify_checkout(root_value: Any, revision_value: Any) -> tuple[Path, str]:
    root = Path(str(root_value)).expanduser().resolve()
    revision = str(revision_value).strip()
    if not root.is_dir() or not (root / ".git").exists():
        raise ValueError("EvoX source_repository must be a Git checkout")
    if not _REVISION_RE.fullmatch(revision):
        raise ValueError("EvoX source_revision must be an exact lowercase Git commit")
    if _git(root, "rev-parse", "HEAD") != revision:
        raise ValueError("EvoX checkout is not at the configured revision")
    if _git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("EvoX checkout must be clean")
    return root, revision


def _tree_digest(path: Path) -> str:
    digest = hashlib.sha256()
    paths = (
        [path]
        if path.is_file()
        else sorted(candidate for candidate in path.rglob("*") if candidate.is_file())
    )
    base = path.parent if path.is_file() else path
    for candidate in paths:
        relative = candidate.relative_to(base).as_posix()
        if "__pycache__" in candidate.parts or candidate.suffix in {".pyc", ".pyo"}:
            continue
        digest.update(relative.encode() + b"\0")
        digest.update(hashlib.sha256(candidate.read_bytes()).digest())
    return digest.hexdigest()


def _file(value, expected, label):
    path = Path(value).resolve(strict=True)
    if (
        not path.is_file()
        or not isinstance(expected, str)
        or not _SHA256.fullmatch(expected)
    ):
        raise ValueError(f"{label} requires a regular file and exact sha256")
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"{label} content changed")
    return str(path)


def validate_native_task(spec, authority="search"):
    """Resolve one prepared task before model contact and again before scoring."""
    if authority not in _AUTHORITIES or not isinstance(spec, Mapping):
        raise ValueError("Native task requires a declared evidence authority")
    task = json.loads(_canonical_bytes(spec))
    if not isinstance(task.get("id"), str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,95}", task["id"]
    ):
        raise ValueError("Native task id must be a safe label")
    bindings = task.get("mode_bindings", {})
    if not isinstance(bindings, dict):
        raise ValueError("Native mode_bindings must be a mapping")
    binding = bindings.get(authority, {})
    if not isinstance(binding, dict):
        raise ValueError("Native mode binding must be a mapping")
    if authority == "final_held_out" and not binding:
        raise ValueError("final_held_out requires an explicit nonempty mode binding")
    _verify_checkout(task["source_repository"], task["source_revision"])
    task["seed_file"] = _file(task["seed_file"], task["seed_sha256"], "Seed")
    prompt = task["public_prompt"]
    if (
        not isinstance(prompt, str)
        or not prompt.strip()
        or len(prompt.encode()) > 200_000
    ):
        raise ValueError("Native task requires a bounded nonempty public prompt")
    if "PLACEHOLDER_REPLACED_BY_GENERATE_CONFIG" in prompt:
        raise ValueError("ARC task prompt was not prepared")
    if hashlib.sha256(prompt.encode()).hexdigest() != task["public_prompt_sha256"]:
        raise ValueError("Native public prompt digest changed")
    if "official_config" in task:
        task["official_config"] = _file(
            task["official_config"], task["official_config_sha256"], "Official config"
        )
    for key in ("evaluator_file", "evaluator_sha256", "evaluator_tree_sha256"):
        if key in binding:
            task[key] = binding[key]
    task["evaluator_file"] = _file(
        task["evaluator_file"], task["evaluator_sha256"], "Evaluator"
    )
    evaluator_tree = Path(
        task.get("evaluator_tree", Path(task["evaluator_file"]).parent)
    )
    if "evaluator_tree" in binding:
        evaluator_tree = Path(binding["evaluator_tree"])
    if _tree_digest(evaluator_tree) != task["evaluator_tree_sha256"]:
        raise ValueError("Native evaluator assets changed")
    task["evaluator_tree"] = str(evaluator_tree.resolve())
    helpers, digests = task.get("helper_files", {}), task.get("helper_sha256", {})
    if (
        not isinstance(helpers, dict)
        or not isinstance(digests, dict)
        or set(helpers) != set(digests)
    ):
        raise ValueError("Every candidate helper requires its own digest")
    for name, path in helpers.items():
        if (
            Path(name).name != name
            or not name.endswith(".py")
            or name == "evox_codec.py"
        ):
            raise ValueError("Candidate helpers must be explicit Python basenames")
        helpers[name] = _file(path, digests[name], "Candidate helper")
    task["helper_files"] = helpers
    env = binding.get("evaluator_env", task.get("evaluator_env", {}))
    if not isinstance(env, dict) or any(
        key
        not in {
            "DATA_ROOT",
            "ARC_TASK_FILE",
            "TASK_NUM",
            "ARC_EVAL_INCLUDE_TEST",
            "ARC_EVAL_USE_TEST_FOR_SCORE",
        }
        or not isinstance(value, str)
        for key, value in env.items()
    ):
        raise ValueError("Native evaluator environment is not allowlisted")
    task["evaluator_env"] = env
    # External prepared data are not covered by the source Git revision.
    data_files = binding.get("data_files", task.get("data_files", {}))
    if not isinstance(data_files, dict):
        raise ValueError("Native data assets require exact file digests")
    for path, digest in data_files.items():
        _file(path, digest, "Evaluator data")
    if "arc_support_evaluator_file" in task:
        task["arc_support_evaluator_file"] = _file(
            task["arc_support_evaluator_file"],
            task["arc_support_evaluator_sha256"],
            "ARC support evaluator",
        )
    task["authority"] = authority
    return task


_TASK_PATHS = {
    "source_repository",
    "seed_file",
    "evaluator_file",
    "evaluator_tree",
    "official_config",
    "arc_support_evaluator_file",
}


def _asset_paths(task, base):
    task = json.loads(_canonical_bytes(task))

    def path(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Native catalog paths must be nonempty strings")
        value = Path(value).expanduser()
        return str((value if value.is_absolute() else base / value).resolve())

    for key in _TASK_PATHS:
        if key in task:
            task[key] = path(task[key])
    task["helper_files"] = {
        key: path(value) for key, value in task.get("helper_files", {}).items()
    }

    def binding(value):
        if not isinstance(value, dict):
            raise ValueError("Native mode binding must be a mapping")
        for key in ("evaluator_file", "evaluator_tree", "arc_support_evaluator_file"):
            if key in value:
                value[key] = path(value[key])
        if "data_files" in value:
            value["data_files"] = {
                path(key): digest for key, digest in value["data_files"].items()
            }
        for key in ("DATA_ROOT", "ARC_TASK_FILE"):
            if key in value.get("evaluator_env", {}):
                value["evaluator_env"][key] = path(value["evaluator_env"][key])

    binding(task)
    bindings = task.get("mode_bindings", {})
    if not isinstance(bindings, dict):
        raise ValueError("Native mode_bindings must be a mapping")
    for value in bindings.values():
        binding(value)
    return task


def load_catalog_task(catalog, task_id, authority="search"):
    """Load any prepared EvoX task, resolving only declared execution paths."""
    catalog = Path(catalog).expanduser().resolve(strict=True)
    value = json.loads(catalog.read_text(encoding="utf-8"))
    if (
        not isinstance(value, dict)
        or type(value.get("schema_version")) is not int
        or value["schema_version"] != 1
    ):
        raise ValueError("Native catalog requires schema_version=1")
    rows = value.get("tasks")
    if (
        not isinstance(rows, list)
        or not rows
        or any(not isinstance(row, dict) for row in rows)
    ):
        raise ValueError("Native catalog requires a nonempty tasks list")
    names = [row.get("id") for row in rows]
    if any(not isinstance(name, str) or not name for name in names) or len(
        set(names)
    ) != len(names):
        raise ValueError("Native catalog task IDs must be nonempty and unique")
    matches = [row for row in rows if row["id"] == task_id]
    if len(matches) != 1:
        raise ValueError("Selected task is absent from the native catalog")
    return validate_native_task(_asset_paths(matches[0], catalog.parent), authority)


def validate_runtime_dependencies(task, runtime_identity):
    """Check requirement metadata in candidate roots without importing packages.

    The worker prepends its declared site-packages roots in this order. The
    controller's installed distributions and current sys.path are not evidence
    about that interpreter. Duplicate names retain the first worker-visible
    distribution, just as Python package resolution does.
    """
    from importlib.metadata import distributions

    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    if not isinstance(task, Mapping) or not isinstance(
        task.get("dependency_requirements"), (list, tuple)
    ):
        raise ValueError("Native task dependency_requirements must be a list")
    requirements = []
    for declared in task["dependency_requirements"]:
        if not isinstance(declared, str) or not declared.strip():
            raise ValueError("Native dependency requirements must be nonempty strings")
        try:
            requirement = Requirement(declared)
        except InvalidRequirement as exc:
            raise ValueError(
                f"Invalid native dependency requirement {declared!r}"
            ) from exc
        if requirement.url or requirement.extras or requirement.marker:
            raise ValueError(
                "Native dependencies support only plain package/version requirements; "
                f"URLs, extras and markers are unsupported: {declared!r}"
            )
        requirements.append(requirement)
    if not requirements:
        return {}
    if not isinstance(runtime_identity, Mapping) or not isinstance(
        runtime_identity.get("software_roots"), (list, tuple)
    ):
        raise ValueError("Native runtime identity must declare software_roots")
    sites = []
    for value in runtime_identity["software_roots"]:
        if (
            not isinstance(value, str)
            or not value
            or "\x00" in value
            or not Path(value).is_absolute()
            or ".." in Path(value).parts
        ):
            raise ValueError(
                "Native runtime software roots must be explicit absolute paths"
            )
        if Path(value).name == "site-packages":
            sites.append(value)
    if not sites:
        raise ValueError(
            "Native runtime identity must declare candidate site-packages roots"
        )
    installed = {}
    for distribution in distributions(path=sites):
        name = distribution.metadata.get("Name")
        if name:
            if not isinstance(name, str):
                raise ValueError(
                    "Native distribution metadata has a nontext package name"
                )
            installed.setdefault(canonicalize_name(name), distribution.version)
    resolved = {}
    for requirement in requirements:
        version = installed.get(canonicalize_name(requirement.name))
        if version is None:
            raise ValueError(
                f"Native Python environment is missing required dependency {requirement}"
            )
        if not isinstance(version, str) or not version.strip():
            raise ValueError(
                f"Native {requirement.name} metadata version must be nonempty text"
            )
        try:
            compatible = Version(version) in requirement.specifier
        except InvalidVersion as exc:
            raise ValueError(
                f"Native {requirement.name} has invalid metadata version {version!r}"
            ) from exc
        if not compatible:
            raise ValueError(
                f"Native {requirement.name} {version} does not satisfy {requirement}"
            )
        resolved[requirement.name] = version
    return resolved


_TASK = "circle_packing_square"
_TASK_PATH = Path("benchmarks/math/circle_packing")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_tree(task_root: Path, repository: Path) -> None:
    """Reject unexpected links or large asset trees before reading their bytes."""
    if task_root.is_symlink():
        raise ValueError("Circle Packing preparation does not accept symlink assets")
    if not task_root.is_dir() or not task_root.resolve().is_relative_to(repository):
        raise ValueError(f"Missing original Circle Packing directory: {_TASK_PATH}")
    entries, total = 0, 0
    for path in task_root.rglob("*"):
        entries += 1
        if entries > 1024:
            raise ValueError("Circle Packing assets exceed preparation bounds")
        if path.is_symlink():
            raise ValueError(
                "Circle Packing preparation does not accept symlink assets"
            )
        if path.is_file():
            size = path.stat().st_size
            total += size
            if size > 8 * 1024**2 or total > 64 * 1024**2:
                raise ValueError("Circle Packing assets exceed preparation bounds")


def _functions(path: Path) -> set[str]:
    return {
        node.name
        for node in ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body
        if isinstance(node, ast.FunctionDef)
    }


def prepare_catalog(repository: Path, revision: str, task: str, output: Path) -> dict:
    """Validate original assets, then exclusively create one portable catalog."""
    from packaging.requirements import Requirement

    if task != _TASK:
        raise ValueError(f"This preparation entrypoint supports only {_TASK}")
    repository = repository.expanduser().resolve(strict=True)
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing catalog: {output}")
    if output.is_relative_to(repository):
        raise ValueError(
            "Catalog output must be outside the original SkyDiscover checkout"
        )
    repository, revision = _verify_checkout(repository, revision)
    task_root = repository / _TASK_PATH
    _check_tree(task_root, repository)
    seed = task_root / "initial_program.py"
    evaluator = task_root / "evaluator.py"
    configuration = task_root / "config.yaml"
    if not {"run_packing"} <= _functions(seed) or not {
        "evaluate",
        "run_with_timeout",
        "validate_packing",
    } <= _functions(evaluator):
        raise ValueError(
            "Original Circle Packing seed/verifier interfaces are unsupported"
        )
    settings = yaml.safe_load(configuration.read_text(encoding="utf-8"))
    prompt_settings = settings.get("prompt") if isinstance(settings, dict) else None
    prompt = (
        prompt_settings.get("system_message")
        if isinstance(prompt_settings, dict)
        else None
    )
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Original config.yaml requires prompt.system_message")
    requirements = set()
    for path in (
        task_root / "requirements.txt",
        task_root / "evaluator/requirements.txt",
    ):
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                declared = line.strip()
                if declared and not declared.startswith("#"):
                    requirement = Requirement(declared)
                    if requirement.url or requirement.extras or requirement.marker:
                        raise ValueError(
                            "Only plain package/version requirements are supported"
                        )
                    requirements.add(str(requirement))
    if not requirements:
        raise ValueError("Original Circle Packing dependency declarations are missing")
    native_task = {
        "id": task,
        "source_repository": str(repository),
        "source_revision": revision,
        "seed_file": str(seed),
        "seed_sha256": _sha(seed),
        "public_prompt": prompt,
        "public_prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "evaluator_file": str(evaluator),
        "evaluator_sha256": _sha(evaluator),
        "evaluator_tree": str(task_root),
        "evaluator_tree_sha256": _tree_digest(task_root),
        "official_config": str(configuration),
        "official_config_sha256": _sha(configuration),
        "dependency_requirements": sorted(requirements),
        "interface": "run_packing() -> (centers, radii, sum_radii)",
        "helper_files": {},
        "helper_sha256": {},
        "evaluator_env": {},
        "data_files": {},
    }
    for authority in ("search", "promotion"):
        validate_native_task(native_task, authority)
    # Only declared execution paths are relativized; prompt bytes are unchanged.
    for key in (
        "source_repository",
        "seed_file",
        "evaluator_file",
        "evaluator_tree",
        "official_config",
    ):
        native_task[key] = Path(
            os.path.relpath(native_task[key], output.parent)
        ).as_posix()
    catalog = {"schema_version": 1, "tasks": [native_task]}
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output.parent,
            prefix=".catalog-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(
                catalog,
                stream,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # Same-directory hard-link publication is atomic and cannot overwrite.
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return catalog


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository",
        required=True,
        type=Path,
        help="Existing clean SkyDiscover Git checkout",
    )
    parser.add_argument(
        "--revision", required=True, help="Exact lowercase 40-character checkout commit"
    )
    parser.add_argument("--task", required=True, choices=[_TASK])
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="New catalog JSON outside that checkout",
    )
    args = parser.parse_args(argv)
    try:
        prepare_catalog(args.repository, args.revision, args.task, args.output)
    except ModuleNotFoundError as exc:
        parser.exit(
            1,
            f"Preparation dependency missing ({exc.name}). Install the pinned AlphaDiana "
            "checkout with [evox-native] extras; see the EvoX package README.\n",
        )
    except (OSError, ValueError, SyntaxError) as exc:
        parser.exit(1, f"Catalog preparation failed: {exc}\n")
    print(f"Prepared {args.task}: {args.output.expanduser().absolute()}")


if __name__ == "__main__":
    main()
