"""Official ALE-Bench task loading and public/private code evaluation."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import ScorerRegistry


from ._source_output import complete_source_output

_FENCE_RE = re.compile(r"```([A-Za-z0-9_+.-]*)\s*\n(.*?)```", re.DOTALL)
_LANGUAGE_ALIASES = {
    "c++": "cpp20",
    "cc": "cpp20",
    "cpp": "cpp20",
    "cxx": "cpp20",
    "py": "python",
    "python3": "python",
    "rs": "rust",
    "ts": "typescript",
    "js": "javascript",
}


def _require_ale_bench():
    try:
        import ale_bench
        from ale_bench import data
    except ImportError as exc:
        raise RuntimeError(
            "ALE-Bench integration requires the 'ale_bench' extra; "
            "install AlphaDiana with .[ale-bench]"
        ) from exc
    return ale_bench, data


class ALEBenchEvaluationError(RuntimeError):
    """An official evaluator failure is not a measured candidate reward."""


def _package_version() -> str:
    try:
        return version("ale_bench")
    except PackageNotFoundError:
        return "unknown"


def _digest_values(values: Any) -> str:
    payload = json.dumps(list(values), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def _problem_ids(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        result = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple)):
        result = [str(part).strip() for part in value if str(part).strip()]
    else:
        raise ValueError("problem_ids must be a list or comma-separated string")
    if len(result) != len(set(result)):
        raise ValueError("problem_ids must not contain duplicates")
    return result


def _image_bytes(image: Any) -> tuple[bytes, bytes]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("ALE-Bench statement images require Pillow") from exc
    if not isinstance(image, Image.Image):
        raise TypeError(f"Unsupported ALE-Bench statement image type {type(image).__name__}")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue(), b"image/png"


def _attachments(statement_images: dict[str, Any]) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    counter = 0
    for _name, value in sorted(statement_images.items()):
        images = value if isinstance(value, list) else [value]
        for image in images:
            counter += 1
            content, mime = _image_bytes(image)
            key = f"image_{counter}"
            result[key] = content
            result[f"{key}_mime"] = mime
    return result


class ALEBenchBenchmark(Benchmark):
    """Load public statements while retaining seed identities for the scorer."""

    name = "ale_bench"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        _ale_bench, data = _require_ale_bench()
        lite_version = bool(config.get("lite_version", True))
        selected = _problem_ids(config.get("problem_ids"))
        available = list(data.list_problem_ids(lite_version=lite_version))
        if selected is None:
            selected = available
        missing = [problem_id for problem_id in selected if problem_id not in available]
        if missing:
            raise ValueError(f"ALE-Bench problem_ids are unavailable: {missing}")
        max_tasks = config.get("max_tasks")
        if max_tasks is not None:
            max_tasks = int(max_tasks)
            if max_tasks < 0:
                raise ValueError("max_tasks must be non-negative")
            selected = selected[:max_tasks]

        code_language = str(config.get("code_language", "cpp20"))
        judge_version = str(config.get("judge_version", "202301"))
        tasks: list[BenchmarkTask] = []
        for problem_id in selected:
            problem = seeds = data_root = None
            try:
                problem, seeds, _standings, _rank_map, data_root = data.load_problem(
                    problem_id=problem_id,
                    lite_version=lite_version,
                )
                statement = str(problem.statement)
                if not statement.strip():
                    raise ValueError(f"ALE-Bench problem {problem_id} has an empty statement")
                constraints = problem.constraints
                score_type = getattr(
                    problem.metadata.score_type, "value", problem.metadata.score_type
                )
                if score_type not in {"maximize", "minimize"}:
                    raise ValueError(
                        f"ALE-Bench problem {problem_id} has unsupported score type {score_type!r}"
                    )
                if not seeds.public:
                    raise ValueError(f"ALE-Bench problem {problem_id} has no public seeds")
                prompt = (
                    f"{statement}\n\n"
                    "Return a complete contest submission as a single fenced code block. "
                    f"Use ALE-Bench language {code_language!r} and judge version "
                    f"{judge_version!r}. The time limit is {constraints.time_limit} seconds "
                    f"and the memory limit is {constraints.memory_limit} bytes."
                )
                tasks.append(
                    BenchmarkTask(
                        task_id=f"ale_bench_{problem_id}",
                        problem=prompt,
                        ground_truth="<protected ALE-Bench evaluator>",
                        metadata={
                            "problem_id": problem_id,
                            "lite_version": lite_version,
                            "code_language": code_language,
                            "judge_version": judge_version,
                            "ale_bench_version": _package_version(),
                            "score_type": score_type,
                            "public_seed_count": len(seeds.public),
                            "public_seeds_digest": _digest_values(seeds.public),
                            "private_seeds_digest": _digest_values(seeds.private),
                        },
                        attachments=_attachments(dict(problem.statement_images)),
                    )
                )
            finally:
                if data_root is not None:
                    shutil.rmtree(data_root, ignore_errors=True)
        return tasks

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return public_text_task(task)

    def default_scorer(self) -> str:
        return "ale_bench"


def _extract_code(answer: str, configured_language: str) -> tuple[str, str]:
    matches = _FENCE_RE.findall(answer)
    if not matches:
        language = "cpp20" if configured_language == "any" else configured_language
        return answer.strip(), language
    tag, code = matches[-1]
    if configured_language == "any":
        language = _LANGUAGE_ALIASES.get(tag.lower(), tag.lower())
        if not language:
            raise ValueError("A fenced ALE-Bench answer must name its code language")
    else:
        language = configured_language
    return code.strip(), language


def _public_search_reward(
    result: Any,
    *,
    score_type: str,
    public_seed_count: int,
    failure_score: float,
) -> tuple[float, float]:
    """Adapt ALE's official absolute score to Diana's higher-is-better reward.

    Public ``Result`` objects intentionally have no relative scores. Their
    absolute score sums only accepted cases. For minimization, a raw inverse
    transform would incorrectly reward a submission that fails every case.
    Full acceptance therefore outranks every partial result; partial credit
    also accounts for accepted coverage.
    """

    judge_result = result.overall_judge_result.value
    if judge_result in {"COMPILATION_ERROR", "INTERNAL_ERROR"}:
        return failure_score, float(result.overall_absolute_score)
    fully_accepted = judge_result == "ACCEPTED"
    if not fully_accepted and not bool(result.allow_score_non_ac):
        return failure_score, float(result.overall_absolute_score)

    absolute_score = float(result.overall_absolute_score)
    if not math.isfinite(absolute_score) or absolute_score < 0:
        raise ValueError("ALE-Bench official public absolute score must be finite and non-negative")
    if public_seed_count < 1:
        raise ValueError("ALE-Bench public seed count must be positive")
    accepted_count = public_seed_count
    if not fully_accepted:
        cases = getattr(result, "case_results", None)
        if (
            not isinstance(cases, Sequence)
            or isinstance(cases, (str, bytes))
            or len(cases) != public_seed_count
        ):
            raise ValueError("Partial ALE result must describe every public seed")
        accepted_count = sum(case.judge_result.value == "ACCEPTED" for case in cases)
        if accepted_count == 0:
            return failure_score, absolute_score
    mean_score = absolute_score / accepted_count
    if score_type == "maximize":
        quality = mean_score / (1.0 + mean_score)
    elif score_type == "minimize":
        quality = 1.0 / (1.0 + mean_score)
    else:
        raise ValueError(f"ALE-Bench has unsupported score type {score_type!r}")
    if fully_accepted:
        return 0.5 + 0.5 * quality, absolute_score
    return 0.5 * accepted_count / public_seed_count * quality, absolute_score


class ALEBenchScorer(Scorer):
    """Run official public search feedback or one-shot private promotion."""

    def __init__(self) -> None:
        self._evaluation_mode = "private"
        self._num_workers = 1
        self._session_duration_seconds: float | None = None
        self._failure_score = -1_000_000_000.0
        self._reuse_containers = False

    @property
    def name(self) -> str:
        return "ale_bench"

    def setup(self, config: dict) -> None:
        self._evaluation_mode = str(config.get("evaluation_mode", "private"))
        if self._evaluation_mode not in {"public", "private"}:
            raise ValueError("ALE-Bench evaluation_mode must be 'public' or 'private'")
        self._num_workers = int(config.get("num_workers", 1))
        if self._num_workers < 1:
            raise ValueError("ALE-Bench num_workers must be positive")
        duration = config.get("session_duration_seconds")
        self._session_duration_seconds = None if duration is None else float(duration)
        self._failure_score = float(config.get("failure_score", self._failure_score))
        if not math.isfinite(self._failure_score) or self._failure_score >= 0:
            raise ValueError("ALE-Bench failure_score must be finite and negative")
        self._reuse_containers = bool(config.get("reuse_containers", False))

    def score(self, task: Any, response: Any) -> ScoreResult:
        expected = str(task.ground_truth)
        predicted = complete_source_output(response)
        if not predicted or not predicted.strip():
            return ScoreResult(False, self._failure_score, expected, predicted, "No code produced")
        session = None
        try:
            ale_bench, _data = _require_ale_bench()
            installed_version = _package_version()
            recorded_version = str(task.metadata["ale_bench_version"])
            if recorded_version != installed_version:
                raise RuntimeError(
                    "ALE-Bench version drift: "
                    f"loaded {installed_version}, expected {recorded_version}"
                )
            code, language = _extract_code(predicted, str(task.metadata["code_language"]))
            if not code:
                raise ValueError("ALE-Bench answer contains no source code")
            if len(code.encode()) > 512 * 1024:
                raise ValueError("ALE-Bench answer exceeds the official 512 KiB code limit")
            kwargs: dict[str, Any] = {
                "problem_id": str(task.metadata["problem_id"]),
                "lite_version": bool(task.metadata["lite_version"]),
                "num_workers": self._num_workers,
                "run_visualization_server": False,
            }
            if self._session_duration_seconds is not None:
                kwargs["session_duration"] = self._session_duration_seconds
            session = ale_bench.start(**kwargs)
            if _digest_values(session.public_seeds) != task.metadata["public_seeds_digest"]:
                raise RuntimeError("ALE-Bench public seed set changed after task loading")
            if _digest_values(session._private_seeds) != task.metadata["private_seeds_digest"]:
                raise RuntimeError("ALE-Bench private seed set changed after task loading")
            judge_version = str(task.metadata["judge_version"])
            if self._evaluation_mode == "public":
                result = session.public_eval(
                    code,
                    code_language=language,
                    judge_version=judge_version,
                    reuse_containers=self._reuse_containers,
                )
                score, absolute_score = _public_search_reward(
                    result,
                    score_type=str(task.metadata["score_type"]),
                    public_seed_count=int(task.metadata["public_seed_count"]),
                    failure_score=self._failure_score,
                )
                metadata = {
                    "evaluation_mode": "public",
                    "absolute_score": absolute_score,
                    "absolute_score_per_seed": absolute_score
                    / int(task.metadata["public_seed_count"]),
                    "relative_score": result.overall_relative_score,
                    "judge_result": result.overall_judge_result.value,
                    "allow_score_non_ac": bool(result.allow_score_non_ac),
                    "score_type": task.metadata["score_type"],
                }
            else:
                result, rank, performance = session.private_eval(
                    code,
                    code_language=language,
                    judge_version=judge_version,
                    reuse_containers=self._reuse_containers,
                )
                score = float(performance)
                metadata = {
                    "evaluation_mode": "private",
                    "absolute_score": result.overall_absolute_score,
                    "relative_score": result.overall_relative_score,
                    "rank": rank,
                    "performance": performance,
                    "judge_result": result.overall_judge_result.value,
                }
            correct = result.overall_judge_result.value == "ACCEPTED"
            return ScoreResult(correct, score, expected, "<submitted code>", "", metadata)
        except Exception as exc:
            raise ALEBenchEvaluationError(
                f"Official ALE-Bench {self._evaluation_mode} evaluation failed"
            ) from exc
        finally:
            if session is not None:
                session.close()


BenchmarkRegistry.register("ale_bench", ALEBenchBenchmark)
ScorerRegistry.register("ale_bench", ALEBenchScorer)

