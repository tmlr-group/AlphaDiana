"""Isolated access to the benchmark API in the pinned LIBERO checkout."""

from __future__ import annotations

import importlib
import importlib.machinery
import os
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

from alphacore.environments.robotics._libero_initial_states import (
    libero_initial_state_load_context,
)
from alphadiana.data_preprocess.core import canonical_json

_LIBERO_IMPORT_LOCK = threading.Lock()


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


@contextmanager
def _checkout_config(import_root: Path) -> Iterator[None]:
    """Give one LIBERO checkout a deterministic, non-interactive config."""

    package_root = import_root / "libero" / "libero"
    previous = os.environ.get("LIBERO_CONFIG_PATH")
    with tempfile.TemporaryDirectory(prefix=".alphaapollo-libero-config-") as config_root:
        # Demonstration HDF5s are a separate optional download. LIBERO warns on
        # every get_libero_path() call when their configured directory is
        # absent, even when only BDDL and Initial States are requested. Point
        # that optional key at an existing empty directory so a full metadata
        # preparation does not emit one misleading warning per Task.
        datasets_root = Path(config_root) / "datasets"
        datasets_root.mkdir()
        config = {
            "benchmark_root": str(package_root),
            "bddl_files": str(package_root / "bddl_files"),
            "init_states": str(package_root / "init_files"),
            "datasets": str(datasets_root),
            "assets": str(package_root / "assets"),
        }
        config_path = Path(config_root) / "config.yaml"
        config_path.write_text(canonical_json(config) + "\n", encoding="utf-8")
        os.environ["LIBERO_CONFIG_PATH"] = config_root
        try:
            yield
        finally:
            if previous is None:
                os.environ.pop("LIBERO_CONFIG_PATH", None)
            else:
                os.environ["LIBERO_CONFIG_PATH"] = previous


@contextmanager
def _initial_state_load_compat(benchmark_module: Any) -> Iterator[None]:
    """Apply the shared compatibility scope to one benchmark module."""

    with libero_initial_state_load_context(getattr(benchmark_module, "torch", None)):
        yield


@contextmanager
def benchmark_api(
    source_root: Path | str,
) -> Iterator[Any]:
    """Yield the benchmark API isolated to one pinned official checkout.

    LIBERO is an optional dependency and is intentionally imported only for the
    canonical checkout path. Any already-imported ``libero`` modules are
    temporarily removed so an installed package from a different checkout
    cannot satisfy the request by accident. The lock covers the complete import
    session: checkout selection temporarily changes process-global import and
    configuration state, so two sessions must not overlap.
    """

    with _LIBERO_IMPORT_LOCK:
        yield from _benchmark_api_locked(source_root)


def _module_uses_checkout(module: Any, import_root: Path) -> bool:
    module_file = getattr(module, "__file__", None)
    if isinstance(module_file, (str, os.PathLike)) and _within(Path(module_file), import_root):
        return True
    module_path = getattr(module, "__path__", ())
    try:
        return any(
            isinstance(entry, (str, os.PathLike)) and _within(Path(entry), import_root)
            for entry in module_path
        )
    except TypeError:
        return False


def _require_no_preloaded_checkout_dependencies(import_root: Path) -> None:
    for name, module in sorted(sys.modules.items()):
        if name == "libero" or name.startswith("libero."):
            continue
        if module is not None and _module_uses_checkout(module, import_root):
            raise RuntimeError(
                "cannot isolate the pinned LIBERO checkout because non-LIBERO module "
                f"{name!r} is already loaded from it"
            )


def _benchmark_api_locked(
    source_root: Path | str,
) -> Iterator[Any]:
    """Run one benchmark import session while ``_LIBERO_IMPORT_LOCK`` is held."""

    root = Path(source_root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"LIBERO source root must be an existing directory, got {root}")
    import_root = root
    _require_no_preloaded_checkout_dependencies(import_root)
    previous_path = list(sys.path)
    previous_dont_write_bytecode = sys.dont_write_bytecode
    previous_pycache_prefix = sys.pycache_prefix
    saved_modules = {
        name: module
        for name, module in sys.modules.items()
        if name == "libero" or name.startswith("libero.")
    }
    with tempfile.TemporaryDirectory(prefix=".alphaapollo-libero-pycache-") as pycache_root:
        try:
            # A clean cache prefix prevents both reading stale checkout bytecode
            # and writing new __pycache__ files into the selected checkout.
            sys.dont_write_bytecode = True
            sys.pycache_prefix = pycache_root
            for name in saved_modules:
                sys.modules.pop(name, None)
            # The seeded namespace below is the only path authority needed for
            # ``libero.*``. Do not expose the checkout root as a general import
            # location: ignored root-level modules could otherwise shadow real
            # runtime dependencies such as torch.
            sys.path[:] = [
                entry
                for entry in sys.path
                if not isinstance(entry, (str, os.PathLike))
                or not _within(Path(entry or os.curdir), import_root)
            ]
            namespace_path = [str(import_root / "libero")]
            namespace = ModuleType("libero")
            namespace.__path__ = namespace_path
            namespace.__package__ = "libero"
            namespace.__spec__ = importlib.machinery.ModuleSpec(
                "libero",
                loader=None,
                is_package=True,
            )
            namespace.__spec__.submodule_search_locations = namespace_path
            sys.modules["libero"] = namespace
            with _checkout_config(import_root):
                try:
                    module = importlib.import_module("libero.libero.benchmark")
                except ImportError as exc:
                    raise RuntimeError(
                        f"could not import the official LIBERO benchmark API from {root}: {exc}"
                    ) from exc
                module_file = getattr(module, "__file__", None)
                if module_file is None or not _within(Path(module_file), import_root):
                    raise RuntimeError(
                        f"LIBERO benchmark API was not loaded from the pinned checkout {root}"
                    )
                get_benchmark_dict = getattr(module, "get_benchmark_dict", None)
                if not callable(get_benchmark_dict):
                    raise RuntimeError("the LIBERO checkout exposes no get_benchmark_dict API")
                with _initial_state_load_compat(module):
                    yield get_benchmark_dict
        finally:
            for name in list(sys.modules):
                if name == "libero" or name.startswith("libero."):
                    sys.modules.pop(name, None)
            sys.modules.update(saved_modules)
            sys.path[:] = previous_path
            sys.pycache_prefix = previous_pycache_prefix
            sys.dont_write_bytecode = previous_dont_write_bytecode
