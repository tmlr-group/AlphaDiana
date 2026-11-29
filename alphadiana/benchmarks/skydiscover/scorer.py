"""Run pinned EvoX verifiers outside candidate-only isolated JSON RPC workers.

The trusted process imports original evaluator/helper code, never submitted
source. Only the legacy candidate transport is overridden; scoring bodies and
prepared private assets remain unchanged.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.abc
import importlib.util
import inspect
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import types
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from alphadiana.scorer.registry import register_scorer
from alphadiana.scorer.base import Scorer, ScoreResult

from . import _codec
from ._codec import Codec
from .catalog import (
    _canonical_bytes,
    _file,
    validate_native_task,
    validate_runtime_dependencies,
)

NAME = "evox_native"
_VERIFIER_LOCK = threading.RLock()


class EvoXEvaluationError(RuntimeError):
    """No attributable candidate measurement; Runner must record an error."""

    error_type = "verifier_error"

    def __init__(self, response: Any, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage
        self.partial_response = response
        response.metadata = {
            **response.metadata,
            "evox_evaluation": {"valid_evaluation": False, "failure_stage": stage},
        }


def _verdict_excerpt(value):
    """Expose the candidate verdict, not its private sandbox traceback paths."""
    text = str(value).strip()
    try:
        diagnostic = json.loads(text)
    except (ValueError, TypeError):
        diagnostic = None
    if isinstance(diagnostic, dict):
        category = diagnostic.get("exception_type")
        if (
            isinstance(category, str)
            and category.isidentifier()
            and len(category) <= 128
        ):
            return category + ": candidate execution failed"
    exception = re.search(r"\b([A-Za-z_]\w*(?:Error|Exception|Interrupt)):", text)
    if exception:
        return exception.group(1) + ": candidate execution failed"
    if "Traceback (most recent call last):" in text:
        text = text.splitlines()[-1]
    return re.sub(r"/(?:[^\s'\"]+/)*[^\s'\"]+", "<path>", text)[:2000]


def _correctness(task, metrics, has_candidate_error):
    if task.get("task_family") == "arc_agi_2" or task["id"] == "arc_agi_2":
        key = (
            "combined_score"
            if task["authority"] == "final_held_out"
            else "train_pass_at_2_score"
        )
        return (
            not has_candidate_error and metrics.get(key) == 1.0,
            "all original held-out pass@2 cases correct"
            if task["authority"] == "final_held_out"
            else "all original training pass@2 cases correct",
        )
    return (
        not has_candidate_error and metrics.get("validity", 1) != 0,
        "original feasibility/validity verdict; not objective optimality",
    )


class CandidateProgramError(RuntimeError):
    """An attributable exception from the restricted candidate, not verifier machinery."""


class _CandidateModule(types.ModuleType):
    def __init__(self, session):
        super().__init__("diana_candidate_proxy")
        self.session = session
        self.errors = []
        self.machinery_errors = []
        self.calls = 0
        self.Evolved = lambda: types.SimpleNamespace(
            reorder=lambda *a, **kw: self.call("Evolved.reorder", a, kw)
        )

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args, **kwargs: self.call(name, args, kwargs)

    def call(self, function, args=(), kwargs=None, timeout_seconds=None):
        codec = Codec()
        try:
            request = {
                "function": function,
                "args": codec.encode(tuple(args)),
                "kwargs": codec.encode(kwargs or {}),
            }
        except Exception as exc:
            self.machinery_errors.append(exc)
            raise
        self.calls += 1
        try:
            result = self.session.call(request, timeout_seconds=timeout_seconds)
        except Exception as exc:
            self.machinery_errors.append(exc)
            raise
        if result.candidate_error:
            self.errors.append(str(result.candidate_error)[:2000])
            raise CandidateProgramError(
                "Candidate execution failed: " + self.errors[-1]
            )
        try:
            return codec.decode(result.value)
        except Exception as exc:
            self.machinery_errors.append(exc)
            raise


class _ProxyLoader(importlib.abc.Loader):
    def __init__(self, proxy):
        self.proxy = proxy

    def create_module(self, spec):
        return self.proxy

    def exec_module(self, module):
        error = getattr(self.proxy.session, "initialization_error", None)
        if error:
            self.proxy.errors.append(str(error)[:2000])
            raise CandidateProgramError(
                "Candidate import failed: " + self.proxy.errors[-1]
            )
        return None


class _ProxyFinder(importlib.abc.MetaPathFinder):
    def __init__(self, name, proxy):
        self.name, self.proxy = name, proxy

    def find_spec(self, fullname, path=None, target=None):
        if fullname == self.name:
            return importlib.util.spec_from_loader(fullname, _ProxyLoader(self.proxy))
        return None


@contextlib.contextmanager
def _trusted_verifier_context(task, proxy, candidate_path, work):
    """Redirect only the exact generated module; other imports remain original."""
    previous_path, previous_argv = list(sys.path), list(sys.argv)
    previous_finders = list(sys.meta_path)
    previous_bytecode = sys.dont_write_bytecode
    previous_cwd = Path.cwd()
    previous_spec = importlib.util.spec_from_file_location
    previous_modules = dict(sys.modules)
    env = task["evaluator_env"]
    previous_env = {key: os.environ.get(key) for key in env}

    def candidate_spec(name, location, *args, **kwargs):
        if Path(location).resolve() == candidate_path:
            return importlib.util.spec_from_loader(name, _ProxyLoader(proxy))
        return previous_spec(name, location, *args, **kwargs)

    evaluator_dir = Path(task["evaluator_file"]).parent
    try:
        sys.dont_write_bytecode = True
        os.environ.update(env)
        os.chdir(work)
        sys.path[:0] = [str(evaluator_dir), str(evaluator_dir.parent)]
        for name in (
            "evaluator",
            "utils",
            "simulator",
            "broadcast",
            "initial_program",
            "solver",
        ):
            sys.modules.pop(name, None)
        sys.meta_path.insert(0, _ProxyFinder(candidate_path.stem, proxy))
        importlib.util.spec_from_file_location = candidate_spec
        yield
    finally:
        importlib.util.spec_from_file_location = previous_spec
        sys.path[:], sys.argv[:] = previous_path, previous_argv
        sys.meta_path[:] = previous_finders
        sys.dont_write_bytecode = previous_bytecode
        os.chdir(previous_cwd)
        for key, value in previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        # Evaluator siblings have generic names (utils, simulator, evaluator).
        # Do not let one task's module leak into the next task's verification.
        roots = (evaluator_dir, evaluator_dir.parent)
        for name, module in list(sys.modules.items()):
            origin = getattr(module, "__file__", None)
            local = origin and any(
                Path(origin).resolve().is_relative_to(root) for root in roots
            )
            if name == candidate_path.stem or local:
                if name in previous_modules:
                    sys.modules[name] = previous_modules[name]
                else:
                    sys.modules.pop(name, None)
        for name in (
            "evaluator",
            "utils",
            "simulator",
            "broadcast",
            "initial_program",
            "solver",
        ):
            if name in previous_modules:
                sys.modules[name] = previous_modules[name]


def _load_verifier(task):
    path = Path(task["evaluator_file"])
    if path.name == "post_discovery_eval.py":
        support = _file(
            task["arc_support_evaluator_file"],
            task["arc_support_evaluator_sha256"],
            "ARC support evaluator",
        )
        support_spec = importlib.util.spec_from_file_location("evaluator", support)
        support_module = importlib.util.module_from_spec(support_spec)
        sys.modules["evaluator"] = support_module
        support_spec.loader.exec_module(support_module)
    name = "diana_original_verifier_" + uuid.uuid4().hex
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        return module
    finally:
        sys.modules.pop(name, None)


def _evaluate_original(task, session):
    """Preserve original verifier logic, changing candidate transport only."""
    proxy = _CandidateModule(session)
    with (
        _VERIFIER_LOCK,
        tempfile.TemporaryDirectory(prefix="diana-verifier-") as directory,
    ):
        work = Path(directory).resolve()
        candidate_path = work / ("candidate_" + uuid.uuid4().hex + ".py")
        # The trusted ARC post-discovery loader checks existence before import.
        candidate_path.touch(mode=0o600)
        output = io.StringIO()
        with (
            _trusted_verifier_context(task, proxy, candidate_path, work),
            contextlib.redirect_stdout(output),
        ):
            module = _load_verifier(task)
            if (
                hasattr(module, "run_with_timeout")
                and next(
                    iter(inspect.signature(module.run_with_timeout).parameters), None
                )
                == "program_path"
            ):
                function = (
                    "get_random_costs"
                    if "txn_scheduling" in str(task["evaluator_file"])
                    else "run_packing"
                )
                module.run_with_timeout = lambda path, timeout_seconds=20: proxy.call(
                    function, timeout_seconds=timeout_seconds
                )
            if Path(task["evaluator_file"]).name == "post_discovery_eval.py":
                module.load_program_module = lambda: proxy
                result = module.evaluate()
            elif hasattr(module, "evaluate"):
                result = module.evaluate(str(candidate_path))
            elif hasattr(module, "main") and hasattr(module, "run_program"):
                sys.argv[:] = [str(task["evaluator_file"]), str(candidate_path)]
                module.main()
                result = json.loads(output.getvalue().splitlines()[-1])
            else:
                raise ValueError(
                    "Original evaluator has no supported evaluation entrypoint"
                )
    if proxy.machinery_errors:
        raise RuntimeError(
            "Candidate RPC transport failed"
        ) from proxy.machinery_errors[-1]
    if proxy.calls == 0 and not proxy.errors:
        raise RuntimeError("Original evaluator did not execute a candidate function")
    if hasattr(result, "metrics") and hasattr(result, "artifacts"):
        metrics, artifacts = result.metrics, result.artifacts
    elif isinstance(result, dict) and "metrics" in result:
        metrics, artifacts = result["metrics"], result.get("artifacts", {})
    elif isinstance(result, dict):
        metrics, artifacts = result, {}
    else:
        raise TypeError("Original evaluator returned an unsupported result")
    if not isinstance(metrics, dict) or not isinstance(artifacts, dict):
        raise TypeError("Original evaluator result fields must be mappings")
    return metrics, artifacts, proxy


@register_scorer(NAME)
class EvoXNativeScorer(Scorer):
    name = NAME

    def setup(self, config):
        from alphadiana.harness.native_program import (
            NativeProgramConfig,
            NativePythonRunner,
        )

        if (
            not isinstance(config, Mapping)
            or "native" not in config
            or set(config) - {"native", "runtime_identity", "control_root"}
        ):
            raise ValueError(
                "Native scorer requires native and optional runtime_identity/control_root"
            )
        if not isinstance(config["native"], Mapping):
            raise ValueError("Native scorer native configuration must be a mapping")
        declared = config.get("runtime_identity")
        if "runtime_identity" in config and (
            not isinstance(declared, dict) or not declared
        ):
            raise ValueError(
                "Declared native runtime identity must be a nonempty mapping"
            )
        control_root = config.get("control_root")
        if "control_root" in config and (
            not isinstance(control_root, (str, Path)) or not str(control_root).strip()
        ):
            raise ValueError("Native scorer control_root must be a nonempty path")
        # The supervising evaluator owns this private registry so it can reap
        # exact registered candidates even after its scorer worker is killed.
        options = {} if control_root is None else {"control_root": Path(control_root)}
        runner = NativePythonRunner(NativeProgramConfig(**config["native"]), **options)
        try:
            # Probe isolation once for this owned runner. Each session still
            # performs its worker bootstrap before importing candidate code.
            actual = runner.preflight()
            if declared is not None and _canonical_bytes(actual) != _canonical_bytes(
                declared
            ):
                raise ValueError("Native runtime differs from its declared preflight")
        except BaseException:
            runner.close()
            raise
        self.runner = runner
        self.runtime_identity = json.loads(_canonical_bytes(actual))

    def teardown(self):
        """The runtime owner reaps exact registered candidates and its private roots."""
        runner = getattr(self, "runner", None)
        if runner is not None:
            runner.close()
            self.runner = None

    def validate_task(self, task):
        """Fail before model contact when the candidate runtime cannot run a task."""
        spec = task.metadata["native_task"]
        bound = validate_native_task(spec, spec["authority"])
        validate_runtime_dependencies(bound, self.runtime_identity)

    def score(self, task, response):
        source = response.answer
        if not isinstance(source, str) or not source.strip():
            raise EvoXEvaluationError(
                response, "source", "Native source must contain nonempty text"
            )
        # Never parse or strip presentation. Even fenced/invalid Python reaches
        # the original verifier's candidate-import guard as these exact bytes;
        # that is an attributable candidate error, not an infrastructure fault.
        try:
            spec = task.metadata["native_task"]
            bound = validate_native_task(spec, spec["authority"])
            dependency_versions = validate_runtime_dependencies(
                bound, self.runtime_identity
            )
            helpers = {
                name: Path(path).read_text(encoding="utf-8")
                for name, path in bound["helper_files"].items()
            }
            helpers["evox_codec.py"] = Path(_codec.__file__).read_text(encoding="utf-8")
            with self.runner.start(
                source, helper_sources=helpers, dispatch_module="evox_codec"
            ) as session:
                metrics, artifacts, proxy = _evaluate_original(bound, session)
            score = float(metrics["combined_score"])
            if not math.isfinite(score):
                raise ValueError(
                    "Original evaluator returned a non-finite combined_score"
                )
            numeric = {
                key: float(value)
                for key, value in metrics.items()
                if type(value) in (float, int) and math.isfinite(float(value))
            }
            if any(
                "error" in values and not isinstance(values["error"], str)
                for values in (metrics, artifacts)
            ):
                raise ValueError("Original evaluator error verdict is not text")
            verdict = metrics.get("error") or artifacts.get("error")
            correct, correct_definition = _correctness(
                bound, metrics, bool(verdict or proxy.errors)
            )
            metadata = {
                "backend": "original-evaluator-candidate-only-native-rpc-v1",
                "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                "evaluator_sha256": bound["evaluator_sha256"],
                "evaluator_tree_sha256": bound["evaluator_tree_sha256"],
                "source_revision": bound["source_revision"],
                "authority": bound["authority"],
                "metrics": numeric,
                "correct_definition": correct_definition,
                "candidate_calls": proxy.calls,
                "transport_only_overrides": "legacy-run_with_timeout-and-exact-module-import",
                "candidate_input_semantics": (
                    "call-by-value-immutable-verifier-inputs-returned-values-only-v1"
                ),
                "runtime_identity": self.runtime_identity,
                "dependency_versions": dependency_versions,
            }
            if verdict or proxy.errors:
                metadata["candidate_error"] = _verdict_excerpt(
                    proxy.errors[-1] if proxy.errors else verdict
                )
            return ScoreResult(
                correct,
                score,
                task.ground_truth,
                "<submitted source>",
                "",
                metadata,
            )
        except EvoXEvaluationError:
            raise
        except Exception as exc:
            raise EvoXEvaluationError(
                response,
                "native_verifier",
                f"Native evaluation failed ({type(exc).__name__})",
            ) from exc
