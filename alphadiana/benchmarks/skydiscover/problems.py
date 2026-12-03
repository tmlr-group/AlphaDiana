"""Pinned SkyDiscover/EvoX single-file problem integration for AlphaDiana."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import math
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import ScorerRegistry

from .._source_output import complete_source_output, select_complete_source

_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")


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


def _git(root: Path, *arguments: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), *arguments],
        text=True,
        stderr=subprocess.STDOUT,
    ).strip()


def _verify_checkout(root_value: Any, revision_value: Any) -> tuple[Path, str]:
    root = Path(str(root_value)).expanduser().resolve()
    revision = str(revision_value).strip()
    if not root.is_dir() or not (root / ".git").exists():
        raise ValueError("EvoX Problems repository_path must be a Git checkout")
    if not _REVISION_RE.fullmatch(revision):
        raise ValueError("EvoX Problems revision must be an exact lowercase Git commit")
    if _git(root, "rev-parse", "HEAD") != revision:
        raise ValueError("EvoX Problems checkout is not at the configured revision")
    if _git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("EvoX Problems checkout must be clean")
    return root, revision


def _safe_path(root: Path, relative_value: Any, *, kind: str) -> Path:
    relative = Path(str(relative_value))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"EvoX Problems {kind} must be a safe relative path")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"EvoX Problems {kind} escapes repository_path") from exc
    if not resolved.exists():
        raise FileNotFoundError(f"EvoX Problems {kind} does not exist: {relative}")
    return resolved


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


def _default_evaluator(problem_root: Path) -> Path:
    container = problem_root / "evaluator"
    if (container / "Dockerfile").is_file() and (container / "evaluate.sh").is_file():
        return container
    for candidate in (problem_root / "evaluator.py", container / "evaluator.py"):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"No supported evaluator found under {problem_root}")


def _load_config(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"EvoX Problems config must contain a mapping: {path}")
    return value


def _problem_specs(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise ValueError("EvoX Problems requires a non-empty 'problems' list")
    specs = []
    for item in value:
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict) or not item.get("path"):
            raise ValueError(
                "Each EvoX problem must be a path string or mapping with 'path'"
            )
        specs.append(dict(item))
    return specs


class EvoXProblemsBenchmark(Benchmark):
    """Expose pinned SkyDiscover problem prompts and seeds, never evaluators."""

    name = "evox_problems"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        root, revision = _verify_checkout(
            config.get("repository_path"), config.get("revision")
        )
        max_source_chars = int(config.get("max_source_chars", 200_000))
        if max_source_chars < 1:
            raise ValueError("max_source_chars must be positive")
        tasks: list[BenchmarkTask] = []
        seen_ids: set[str] = set()
        for raw_spec in _problem_specs(config.get("problems")):
            problem_root = _safe_path(root, raw_spec["path"], kind="problem path")
            if not problem_root.is_dir():
                raise ValueError("EvoX Problems problem path must be a directory")
            problem_id = str(raw_spec.get("id", problem_root.name))
            if not _SAFE_ID_RE.fullmatch(problem_id) or problem_id in seen_ids:
                raise ValueError(f"Unsafe or duplicate EvoX problem id {problem_id!r}")
            seen_ids.add(problem_id)
            config_path = None
            if raw_spec.get("config"):
                config_path = _safe_path(root, raw_spec["config"], kind="config")
            elif (problem_root / "config.yaml").is_file():
                config_path = problem_root / "config.yaml"
            native = _load_config(config_path)
            kernelbench = raw_spec.get("kernelbench")
            sky_festival = (
                problem_root == root / "benchmarks" / "image_gen" / "sky_festival"
            )
            hotpot_qa = (
                problem_root
                == root / "benchmarks" / "prompt_optimization" / "hotpot_qa"
            )
            gpu_root = root / "benchmarks" / "gpu_mode"
            gpu_mode_task = problem_root.parent == gpu_root
            if gpu_mode_task and (
                problem_root.name not in {"vecadd", "grayscale", "trimul", "mla_decode"}
                or config_path != problem_root / "config.yaml"
                or any(
                    key in raw_spec
                    for key in ("initial_program", "evaluator", "kernelbench")
                )
            ):
                raise ValueError(
                    "GPU Mode requires its original task, seed, and evaluator"
                )
            if sky_festival:
                if config_path != problem_root / "config.yaml" or any(
                    key in raw_spec
                    for key in ("initial_program", "evaluator", "kernelbench")
                ):
                    raise ValueError(
                        "Sky Festival requires its original image benchmark assets"
                    )
                evaluator = _safe_path(
                    root,
                    problem_root.relative_to(root) / "evaluator.py",
                    kind="evaluator",
                )
                initial_bytes = b""
                initial_path = None
                default_suffix = ".txt"
                kernelbench_env = None
            elif kernelbench is None:
                initial = _safe_path(
                    root,
                    raw_spec.get(
                        "initial_program",
                        (problem_root / "initial_program.py").relative_to(root),
                    ),
                    kind="initial_program",
                )
                if not initial.is_file():
                    raise ValueError("EvoX Problems initial_program must be a file")
                evaluator = (
                    _safe_path(root, raw_spec["evaluator"], kind="evaluator")
                    if raw_spec.get("evaluator")
                    else _default_evaluator(problem_root)
                )
                initial_path = initial.relative_to(root).as_posix()
                initial_bytes = initial.read_bytes()
                default_suffix = initial.suffix
                kernelbench_env = None
            else:
                from ._problems.kernelbench import resolve_kernelbench

                if (
                    problem_root != root / "benchmarks" / "kernelbench"
                    or config_path != problem_root / "config.yaml"
                    or "initial_program" in raw_spec
                    or "evaluator" in raw_spec
                ):
                    raise ValueError(
                        "KernelBench requires its original resolver and evaluator"
                    )
                with _checkout_import(root):
                    resolution = resolve_kernelbench(
                        problem_root, native["benchmark"], kernelbench
                    )
                evaluator = resolution.evaluator_path
                initial_path = None
                initial_bytes = resolution.initial_source.encode("utf-8")
                default_suffix = ".py"
                kernelbench_env = resolution.env_vars
            if hotpot_qa and (
                config_path
                not in {
                    problem_root / "config_evox.yaml",
                    problem_root / "config_adaevolve.yaml",
                }
                or evaluator != problem_root / "evaluator.py"
                or initial_path
                != (problem_root / "initial_prompt.txt").relative_to(root).as_posix()
            ):
                raise ValueError(
                    "HotPotQA requires its original prompt and evaluator assets"
                )
            initial_text = initial_bytes.decode("utf-8")
            if len(initial_text) > max_source_chars:
                raise ValueError(
                    f"EvoX problem {problem_id} initial program exceeds max_source_chars"
                )
            prompt_config = native.get("prompt", {})
            system_message = (
                str(prompt_config.get("system_message", ""))
                if isinstance(prompt_config, dict)
                else ""
            )
            language = str(raw_spec.get("language", native.get("language", "python")))
            evaluator_config = native.get("evaluator", {})
            if not isinstance(evaluator_config, dict):
                evaluator_config = {}
            suffix = str(raw_spec.get("file_suffix", default_suffix))
            if (kernelbench is not None or gpu_mode_task) and (
                language != "python" or suffix != ".py"
            ):
                raise ValueError("GPU candidates must be Python source files")
            mode = str(raw_spec.get("mode", "train"))
            if mode not in {"train", "test"}:
                raise ValueError("EvoX Problems mode must be 'train' or 'test'")
            prompt = (f"{system_message}\n\n" if system_message else "") + (
                "Improve the following seed program for the objective above. Return the complete "
                f"{language} source as one fenced code block; do not return a diff.\n\n"
                f"```{language}\n{initial_text}\n```"
            )
            if sky_festival:
                if not system_message or native.get("language") != "image":
                    raise ValueError(
                        "Sky Festival requires the original public image prompt"
                    )
                prompt = (
                    f"{system_message}\n\nReturn only the detailed image-generation prompt. "
                    "A separate generator will render it."
                )
            tasks.append(
                BenchmarkTask(
                    task_id=f"evox_{problem_id}",
                    problem=prompt,
                    ground_truth="<protected SkyDiscover evaluator>",
                    metadata={
                        "problem_id": problem_id,
                        "repository_path": str(root),
                        "revision": revision,
                        "initial_program": initial_path,
                        **({"sky_festival": system_message} if sky_festival else {}),
                        **({"hotpot_qa": True} if hotpot_qa else {}),
                        "initial_digest": hashlib.sha256(initial_bytes).hexdigest(),
                        **(
                            {"kernelbench_env": kernelbench_env}
                            if kernelbench_env is not None
                            else {}
                        ),
                        "evaluator": evaluator.relative_to(root).as_posix(),
                        "evaluator_digest": _tree_digest(evaluator),
                        **(
                            {"gpu_mode_tree_digest": _tree_digest(gpu_root)}
                            if gpu_mode_task
                            else {}
                        ),
                        "config": None
                        if config_path is None
                        else config_path.relative_to(root).as_posix(),
                        "config_digest": None
                        if config_path is None
                        else hashlib.sha256(config_path.read_bytes()).hexdigest(),
                        "file_suffix": suffix,
                        "language": language,
                        "mode": mode,
                        "evaluator_timeout": int(evaluator_config.get("timeout", 360)),
                        "evaluator_max_retries": int(
                            evaluator_config.get("max_retries", 0)
                        ),
                        "cascade_evaluation": bool(
                            evaluator_config.get("cascade_evaluation", True)
                        ),
                        "cascade_thresholds": list(
                            evaluator_config.get("cascade_thresholds", [0.3, 0.6])
                        ),
                    },
                )
            )
        return tasks

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return public_text_task(task)

    def default_scorer(self) -> str:
        return "evox_problems"


@contextmanager
def _checkout_import(root: Path):
    root_text = str(root)
    old_dont_write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, root_text)
    try:
        module = importlib.import_module("skydiscover")
        origin = Path(module.__file__ or "").resolve()
        try:
            origin.relative_to(root)
        except ValueError as exc:
            raise RuntimeError(
                "Import resolution selected a different skydiscover installation; "
                "run evaluation in a fresh worker with the pinned checkout installed"
            ) from exc
        yield
    finally:
        if sys.path and sys.path[0] == root_text:
            sys.path.pop(0)
        sys.dont_write_bytecode = old_dont_write_bytecode


class EvoXProblemsScorer(Scorer):
    """Evaluate complete source with the exact pinned SkyDiscover evaluator."""

    def __init__(self) -> None:
        self._failure_score = -1_000_000_000.0
        self._kernelbench_gpu = None
        self._image_config = None
        self._hotpot_config = None
        self._provider_key = None
        self._provider_base = None

    @property
    def name(self) -> str:
        return "evox_problems"

    def setup(self, config: dict) -> None:
        self._kernelbench_gpu = None
        self._image_config = config.get("sky_festival")
        self._hotpot_config = config.get("hotpot_qa")
        self._provider_key = config.get("api_key")
        self._provider_base = config.get("api_base")
        if self._image_config is not None or self._hotpot_config is not None:
            if not isinstance(self._provider_key, str) or not self._provider_key:
                raise ValueError(
                    "SkyDiscover model-based evaluation requires a scorer API key"
                )
        if self._hotpot_config is not None and (
            not isinstance(self._hotpot_config, dict)
            or self._hotpot_config.keys() != {"index_root", "hf_home"}
            or any(
                not isinstance(value, str) or not Path(value).is_absolute()
                for value in self._hotpot_config.values()
            )
        ):
            raise ValueError("HotPotQA requires absolute index_root and hf_home paths")
        if self._image_config is not None:
            if not isinstance(self._image_config, dict) or set(self._image_config) - {
                "generator_model",
                "judge_model",
            }:
                raise ValueError(
                    "Sky Festival accepts only generator_model and judge_model"
                )
            if any(
                not isinstance(value, str) or not value.strip()
                for value in self._image_config.values()
            ):
                raise ValueError("Sky Festival model names must be nonempty strings")
        if "gpu_mode" in config:
            from ._problems.kernelbench import parse_kernelbench_gpu

            self._kernelbench_gpu = parse_kernelbench_gpu(config["gpu_mode"])
        self._failure_score = float(config.get("failure_score", self._failure_score))
        if not math.isfinite(self._failure_score):
            raise ValueError("EvoX Problems failure_score must be finite")

    def validate_task(self, task: BenchmarkTask) -> None:
        gpu_task = (
            "kernelbench_env" in task.metadata
            or "gpu_mode_tree_digest" in task.metadata
        )
        if gpu_task != (self._kernelbench_gpu is not None):
            raise ValueError("GPU tasks require an explicit local image and GPU device")
        if ("sky_festival" in task.metadata) != (self._image_config is not None):
            raise ValueError("Sky Festival requires the image scorer configuration")
        if bool(task.metadata.get("hotpot_qa")) != (self._hotpot_config is not None):
            raise ValueError("HotPotQA requires the staged scorer configuration")
        if self._hotpot_config is not None:
            index = Path(self._hotpot_config["index_root"])
            if not (
                (index / "bm25s_retriever").is_dir()
                and (index / "wiki.abstracts.2017.jsonl").is_file()
                and Path(self._hotpot_config["hf_home"]).is_dir()
            ):
                raise ValueError(
                    "HotPotQA requires the staged index, corpus, and dataset cache"
                )

    def score(self, task: Any, response: Any) -> ScoreResult:
        expected = str(task.ground_truth)
        predicted = complete_source_output(response)
        if not predicted or not predicted.strip():
            return ScoreResult(
                False, self._failure_score, expected, predicted, "No source produced"
            )
        evaluator = None
        try:
            self.validate_task(task)
            root, revision = _verify_checkout(
                task.metadata["repository_path"], task.metadata["revision"]
            )
            evaluator_path = _safe_path(
                root, task.metadata["evaluator"], kind="evaluator"
            )
            kernelbench_env = task.metadata.get("kernelbench_env")
            image_prompt = task.metadata.get("sky_festival")
            gpu_mode_digest = task.metadata.get("gpu_mode_tree_digest")
            gpu_task = kernelbench_env is not None or gpu_mode_digest is not None
            if gpu_mode_digest is not None:
                gpu_root = root / "benchmarks" / "gpu_mode"
                if (
                    evaluator_path.parent.parent != gpu_root
                    or _tree_digest(gpu_root) != gpu_mode_digest
                ):
                    raise RuntimeError(
                        "SkyDiscover GPU Mode assets changed after task loading"
                    )
            if kernelbench_env is None and image_prompt is None:
                initial = _safe_path(
                    root, task.metadata["initial_program"], kind="initial_program"
                )
                if (
                    hashlib.sha256(initial.read_bytes()).hexdigest()
                    != task.metadata["initial_digest"]
                ):
                    raise RuntimeError(
                        "EvoX Problems initial program changed after task loading"
                    )
            if _tree_digest(evaluator_path) != task.metadata["evaluator_digest"]:
                raise RuntimeError("EvoX Problems evaluator changed after task loading")
            config_path_value = task.metadata.get("config")
            if config_path_value:
                config_path = _safe_path(root, config_path_value, kind="config")
                if (
                    hashlib.sha256(config_path.read_bytes()).hexdigest()
                    != task.metadata["config_digest"]
                ):
                    raise RuntimeError(
                        "EvoX Problems config changed after task loading"
                    )
            hotpot = bool(task.metadata.get("hotpot_qa"))
            if hotpot:
                from ._problems.hotpot import score_prompt

                metrics, artifacts = score_prompt(
                    root,
                    evaluator_path,
                    prompt=predicted,
                    index_root=Path(self._hotpot_config["index_root"]),
                    hf_home=Path(self._hotpot_config["hf_home"]),
                    api_key=self._provider_key,
                    api_base=self._provider_base,
                    timeout=task.metadata["evaluator_timeout"],
                )
                score = float(metrics["combined_score"])
                if not math.isfinite(score) or not 0 <= score <= 1:
                    raise ValueError("HotPotQA returned an invalid exact-match score")
                return ScoreResult(
                    True,
                    score,
                    expected,
                    predicted,
                    metadata={
                        "metrics": metrics,
                        "artifacts": artifacts,
                        "mode": task.metadata["mode"],
                    },
                )
            if image_prompt is not None:
                from openai import OpenAI

                from ._problems.sky_festival import evaluate_prompt

                with OpenAI(
                    api_key=self._provider_key,
                    base_url=self._provider_base,
                    max_retries=0,
                    timeout=task.metadata["evaluator_timeout"],
                ) as client:
                    image_score = evaluate_prompt(
                        evaluator_path,
                        prompt=predicted,
                        task_prompt=image_prompt,
                        client=client,
                        generator_model=self._image_config.get(
                            "generator_model", "gpt-5"
                        ),
                        judge_model=self._image_config.get("judge_model", "gpt-5"),
                    )
                return ScoreResult(
                    True,
                    image_score["combined_score"],
                    expected,
                    predicted,
                    metadata={
                        "revision": revision,
                        "mode": task.metadata["mode"],
                        **image_score,
                    },
                )
            with _checkout_import(root):
                from skydiscover.config import EvaluatorConfig
                from skydiscover.evaluation import create_evaluator

                source = select_complete_source(
                    predicted,
                    str(task.metadata["language"]),
                )
                if not source or not source.strip():
                    raise ValueError("EvoX Problems answer contains no source")

                native_config = EvaluatorConfig(
                    evaluation_file=str(evaluator_path),
                    file_suffix=str(task.metadata["file_suffix"]),
                    timeout=int(task.metadata["evaluator_timeout"]),
                    max_retries=int(task.metadata["evaluator_max_retries"]),
                    cascade_evaluation=bool(task.metadata["cascade_evaluation"]),
                    cascade_thresholds=list(task.metadata["cascade_thresholds"]),
                )
                if kernelbench_env is not None:
                    from ._problems.kernelbench_podman import (
                        KernelBenchPodmanEvaluator,
                    )

                    evaluator = KernelBenchPodmanEvaluator(
                        str(evaluator_path),
                        native_config,
                        gpu=self._kernelbench_gpu,
                        env_vars=kernelbench_env,
                        seed_sha256=task.metadata["initial_digest"],
                    )
                elif gpu_mode_digest is not None:
                    from ._problems.gpu_podman import GPUModePodmanEvaluator

                    evaluator = GPUModePodmanEvaluator(
                        str(evaluator_path), native_config, gpu=self._kernelbench_gpu
                    )
                elif evaluator_path.is_dir():
                    from ._problems.podman import PodmanEvaluator

                    evaluator = PodmanEvaluator(
                        str(evaluator_path), native_config, max_concurrent=1
                    )
                else:
                    evaluator = create_evaluator(native_config, max_concurrent=1)
                result = asyncio.run(
                    evaluator.evaluate_program(
                        source,
                        str(task.metadata["problem_id"]),
                        mode=str(task.metadata["mode"]),
                    )
                )
            # Pinned Python evaluators return textual candidate verdicts, while
            # evaluator machinery returns a numeric error sentinel. The original
            # container wrapper moves a returned text error into artifacts and
            # sets status=error; raised exceptions additionally carry traceback.
            status = result.artifacts.get("status", "success")
            timed_out = bool(result.metrics.get("timeout")) or status == "timeout"
            if timed_out:
                error = EvoXEvaluationError(
                    response,
                    "result",
                    "SkyDiscover returned an unsuccessful evaluation",
                )
                response.metadata["evox_evaluation"].update(
                    timed_out=True, timeout_seconds=native_config.timeout
                )
                raise error
            metric_error = result.metrics.get("error")
            artifact_error = result.artifacts.get("error")
            gpu_candidate_failure = (
                gpu_mode_digest is not None
                and result.metrics.get("combined_score") == 0
                and result.metrics.get("correctness") == 0
                and result.artifacts.get("failure_stage") in {"import", "correctness"}
            )
            machinery_error = (
                ("error" in result.metrics and not isinstance(metric_error, str))
                or ("error" in result.artifacts and not isinstance(artifact_error, str))
                or any(key in result.artifacts for key in ("exit_code", "raw_output"))
                or ("traceback" in result.artifacts and not gpu_candidate_failure)
                or (
                    isinstance(artifact_error, str)
                    and artifact_error.startswith("evaluate() returned ")
                )
            )
            returned_error = (
                isinstance(metric_error, str)
                or isinstance(artifact_error, str)
                or gpu_candidate_failure
            )
            if machinery_error or (
                status != "success" and not (status == "error" and returned_error)
            ):
                raise EvoXEvaluationError(
                    response,
                    "result",
                    "SkyDiscover returned an unsuccessful evaluation",
                )
            score = float(
                result.metrics.get("combined_score", self._failure_score)
                if returned_error
                else result.metrics["combined_score"]
            )
            if not math.isfinite(score):
                raise ValueError("EvoX Problems evaluator returned a non-finite score")
            metadata = {
                "revision": revision,
                "mode": task.metadata["mode"],
                "container_runtime": "podman"
                if evaluator_path.is_dir() or gpu_task
                else None,
                "evaluator_image": getattr(evaluator, "image_tag", None),
                **(
                    {
                        "gpu_device": self._kernelbench_gpu.device,
                        "gpu_model": getattr(evaluator, "gpu_model", None),
                    }
                    if self._kernelbench_gpu is not None
                    else {}
                ),
                "metrics": {
                    key: float(value)
                    for key, value in result.metrics.items()
                    if isinstance(value, (int, float)) and math.isfinite(float(value))
                },
                "artifact_keys": sorted(result.artifacts),
            }
            if returned_error:
                # Keep the verdict as diagnostic metadata, not the reserved
                # top-level error key used for scorer machinery exceptions.
                metadata["candidate_error"] = (
                    metric_error if isinstance(metric_error, str) else artifact_error
                )
            return ScoreResult(
                not returned_error and result.metrics.get("validity", 1.0) != 0.0,
                score,
                expected,
                "<submitted source>",
                "",
                metadata,
            )
        except EvoXEvaluationError:
            raise
        except Exception as exc:
            raise EvoXEvaluationError(
                response,
                "execution",
                f"SkyDiscover evaluation failed ({type(exc).__name__})",
            ) from None
        finally:
            if evaluator is not None:
                try:
                    evaluator.close()
                except Exception as exc:
                    raise EvoXEvaluationError(
                        response,
                        "cleanup",
                        f"SkyDiscover evaluator cleanup failed ({type(exc).__name__})",
                    ) from None


BenchmarkRegistry.register("evox_problems", EvoXProblemsBenchmark)
ScorerRegistry.register("evox_problems", EvoXProblemsScorer)


# Public preparation APIs preserve the exact evaluator checkout/digest contract.
source_tree_digest = _tree_digest
verify_source_checkout = _verify_checkout
