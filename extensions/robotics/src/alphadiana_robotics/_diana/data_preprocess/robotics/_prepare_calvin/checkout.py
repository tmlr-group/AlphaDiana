"""Isolated access to the evaluation protocol in the pinned CALVIN checkout.

The official 1,000 evaluation chains are whatever
``calvin_agent.evaluation.multistep_sequences.get_sequences(1000)`` returns, so
this module executes that upstream file rather than reimplementing it. Importing
it the ordinary way is not an option for a metadata preparer: the package's
``__init__`` chain reaches ``calvin_agent.models.mcil`` and pulls in torch,
pytorch-lightning, hydra, OpenCV and pyhash, none of which a CPU-only build
needs. ``multistep_sequences`` itself imports exactly one upstream name,
``temp_seed``, so that one function is executed straight out of the pinned
``utils.py`` source and everything heavier is left unimported.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.machinery
import importlib.util
import multiprocessing
import sys
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import yaml

_CALVIN_IMPORT_LOCK = threading.Lock()

_EVALUATION_RELATIVE = Path("calvin_models") / "calvin_agent" / "evaluation"
_ANNOTATIONS_RELATIVE = Path("calvin_models") / "conf" / "annotations"
_TASKS_RELATIVE = Path("calvin_models") / "conf" / "callbacks" / "rollout" / "tasks"

_SHIMMED_MODULES = (
    "calvin_agent",
    "calvin_agent.evaluation",
    "calvin_agent.evaluation.utils",
    "calvin_agent.evaluation.multistep_sequences",
)


@dataclass(frozen=True, slots=True)
class ChainEnumeration:
    """The upstream protocol surface a CALVIN build reads, and nothing else."""

    get_sequences: Any
    task_names: tuple[str, ...]
    validation_instructions: Mapping[str, str]


def _upstream_temp_seed(evaluation_root: Path) -> Any:
    """Execute upstream ``temp_seed`` without importing ``utils``' dependencies.

    Extracting the definition from the pinned source keeps the seeding
    behaviour upstream's, not ours: ``get_sequences`` shuffles the chain list
    under this contextmanager, so a divergence here would silently renumber
    every chain.
    """

    source_path = evaluation_root / "utils.py"
    try:
        source = source_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"could not read the pinned CALVIN {source_path}: {exc}") from exc
    module = ast.parse(source, filename=str(source_path))
    definition = next(
        (
            node
            for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name == "temp_seed"
        ),
        None,
    )
    if definition is None:
        raise RuntimeError(f"the pinned CALVIN {source_path} defines no temp_seed")
    decorators = {ast.unparse(node) for node in definition.decorator_list}
    if decorators != {"contextlib.contextmanager"}:
        raise RuntimeError(
            f"the pinned CALVIN temp_seed carries unexpected decorators {sorted(decorators)}; "
            "the enumeration shim assumes a single contextlib.contextmanager"
        )
    namespace: dict[str, Any] = {"np": np, "contextlib": contextlib}
    exec(  # noqa: S102 - upstream source from a revision-verified checkout
        compile(
            ast.Module(body=[definition], type_ignores=[]),
            filename=str(source_path),
            mode="exec",
        ),
        namespace,
    )
    return namespace["temp_seed"]


def _require_fork_start_method() -> None:
    """Refuse a start method upstream's process pool cannot survive here.

    ``get_sequences`` fans out over a ``ProcessPoolExecutor``. Its worker
    function is pickled by qualified name, and the module holding it exists
    only in this process's ``sys.modules``, so a re-importing start method
    (``spawn``, ``forkserver``) would fail in the child.
    """

    method = multiprocessing.get_start_method(allow_none=False)
    if method != "fork":
        raise RuntimeError(
            f"CALVIN chain enumeration requires the 'fork' start method, got {method!r}: "
            "upstream get_sequences distributes work to a process pool that would have to "
            "re-import the pinned evaluation module by name in each child"
        )


def _load_yaml_mapping(path: Path) -> Mapping[str, Any]:
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RuntimeError(f"could not read the pinned CALVIN {path}: {exc}") from exc
    if not isinstance(loaded, Mapping):
        raise RuntimeError(f"the pinned CALVIN {path} is not a mapping")
    return loaded


def _validation_instructions(annotations_root: Path) -> dict[str, str]:
    """Return the one canonical instruction per task, as the evaluator reads it.

    ``evaluate_policy.py`` takes ``val_annotations[subtask][0]``; anything after
    index 0 is not part of the protocol.
    """

    path = annotations_root / "new_playtable_validation.yaml"
    loaded = _load_yaml_mapping(path)
    instructions: dict[str, str] = {}
    for task_name, entries in loaded.items():
        if not isinstance(entries, list) or not entries:
            raise RuntimeError(f"CALVIN validation annotation for {task_name!r} is empty")
        instruction = entries[0]
        if not isinstance(instruction, str) or not instruction.strip():
            raise RuntimeError(
                f"CALVIN validation annotation for {task_name!r} is not a non-empty string"
            )
        instructions[str(task_name)] = instruction
    if not instructions:
        raise RuntimeError(f"the pinned CALVIN {path} declares no validation instructions")
    return instructions


def _task_names(tasks_root: Path) -> tuple[str, ...]:
    path = tasks_root / "new_playtable_tasks.yaml"
    loaded = _load_yaml_mapping(path)
    tasks = loaded.get("tasks")
    if not isinstance(tasks, Mapping) or not tasks:
        raise RuntimeError(f"the pinned CALVIN {path} declares no tasks")
    return tuple(str(name) for name in tasks)


@contextmanager
def chain_enumeration(source_root: Path | str) -> Iterator[ChainEnumeration]:
    """Yield the official chain enumeration bound to one pinned checkout.

    The lock covers the whole session because seeding the ``calvin_agent``
    namespace mutates process-global import state.
    """

    with _CALVIN_IMPORT_LOCK:
        yield from _chain_enumeration_locked(source_root)


def _chain_enumeration_locked(source_root: Path | str) -> Iterator[ChainEnumeration]:
    root = Path(source_root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"CALVIN source root must be an existing directory, got {root}")
    evaluation_root = root / _EVALUATION_RELATIVE
    if not evaluation_root.is_dir():
        raise RuntimeError(f"the pinned CALVIN checkout has no evaluation package at {root}")
    _require_fork_start_method()

    for name in _SHIMMED_MODULES:
        if name in sys.modules:
            raise RuntimeError(
                f"cannot isolate the pinned CALVIN checkout because {name!r} is already "
                "imported; the preparer must own the calvin_agent namespace for the session"
            )

    previous_dont_write_bytecode = sys.dont_write_bytecode
    try:
        # Upstream ships no __pycache__ and the checkout must stay byte-identical
        # to the pinned commit, which provenance verification re-checks.
        sys.dont_write_bytecode = True

        package = ModuleType("calvin_agent")
        package.__path__ = []  # namespace-only: never import the real __init__
        sys.modules["calvin_agent"] = package
        evaluation = ModuleType("calvin_agent.evaluation")
        evaluation.__path__ = []
        sys.modules["calvin_agent.evaluation"] = evaluation

        utils = ModuleType("calvin_agent.evaluation.utils")
        utils.temp_seed = _upstream_temp_seed(evaluation_root)
        sys.modules["calvin_agent.evaluation.utils"] = utils

        module_name = "calvin_agent.evaluation.multistep_sequences"
        spec = importlib.util.spec_from_file_location(
            module_name,
            evaluation_root / "multistep_sequences.py",
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(
                f"could not load the pinned CALVIN chain enumeration from {evaluation_root}"
            )
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            raise RuntimeError(
                f"could not execute the pinned CALVIN chain enumeration from {root}: {exc}"
            ) from exc

        get_sequences = getattr(module, "get_sequences", None)
        if not callable(get_sequences):
            raise RuntimeError("the CALVIN checkout exposes no get_sequences API")
        upstream_tasks = getattr(module, "tasks", None)
        if not isinstance(upstream_tasks, Mapping) or not upstream_tasks:
            raise RuntimeError("the CALVIN checkout exposes no symbolic task table")

        instructions = _validation_instructions(root / _ANNOTATIONS_RELATIVE)
        declared = _task_names(root / _TASKS_RELATIVE)
        missing = sorted(set(upstream_tasks) - set(instructions))
        if missing:
            raise RuntimeError(
                f"the pinned CALVIN checkout has no validation instruction for {missing}"
            )
        if set(declared) != set(upstream_tasks):
            raise RuntimeError(
                "the pinned CALVIN task oracle configuration and symbolic transition table "
                "declare different task sets"
            )

        yield ChainEnumeration(
            get_sequences=get_sequences,
            task_names=declared,
            validation_instructions=instructions,
        )
    finally:
        for name in _SHIMMED_MODULES:
            sys.modules.pop(name, None)
        sys.dont_write_bytecode = previous_dont_write_bytecode
