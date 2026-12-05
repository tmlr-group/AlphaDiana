"""Official ALE-Bench task loading and public/private code evaluation."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
from collections.abc import Mapping, Sequence
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import ScorerRegistry


from .._source_output import complete_source_output

_FENCE_RE = re.compile(r"```([A-Za-z0-9_+.-]*)\s*\n(.*?)```", re.DOTALL)
ALE_WORKSPACE_SOURCE = "solution.cpp"
ALE_DOCKER_CLIENT_TIMEOUT_SECONDS = 900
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


def _configure_docker_client_timeout() -> None:
    """Allow a contended container API to finish official setup requests."""
    try:
        import docker.client as docker_client
    except ImportError:
        return
    docker_client.DEFAULT_TIMEOUT_SECONDS = ALE_DOCKER_CLIENT_TIMEOUT_SECONDS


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
        raise TypeError(
            f"Unsupported ALE-Bench statement image type {type(image).__name__}"
        )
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
        profile = config.get("execution_profile", "docker")
        if profile == "macos-python-ahc027-v1":
            return _native_tasks(config)
        if profile != "docker" or "native" in config:
            raise ValueError(
                "Unsupported ALE execution profile or inapplicable native settings"
            )
        _ale_bench, data = _require_ale_bench()
        lite_version = bool(config.get("lite_version", True))
        public_seed_set = config.get("public_seed_set", "default")
        if public_seed_set not in ("default", "full"):
            raise ValueError("ALE public_seed_set must be default or full")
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
                public_seeds = seeds.public
                seed_metadata = {}
                if lite_version and public_seed_set == "full":
                    # ALE selects both halves with one flag. Bind both official
                    # sessions so private evaluation keeps the Lite seed manifest.
                    _, full, _, _, full_root = data.load_problem(
                        problem_id=problem_id, lite_version=False
                    )
                    try:
                        public_seeds = full.public
                        seed_metadata = {
                            "public_seed_set": "full",
                            "lite_public_seeds_digest": _digest_values(seeds.public),
                            "full_private_seeds_digest": _digest_values(full.private),
                        }
                    finally:
                        shutil.rmtree(full_root, ignore_errors=True)
                statement = str(problem.statement)
                if not statement.strip():
                    raise ValueError(
                        f"ALE-Bench problem {problem_id} has an empty statement"
                    )
                constraints = problem.constraints
                score_type = getattr(
                    problem.metadata.score_type, "value", problem.metadata.score_type
                )
                if score_type not in {"maximize", "minimize"}:
                    raise ValueError(
                        f"ALE-Bench problem {problem_id} has unsupported score type {score_type!r}"
                    )
                if not public_seeds:
                    raise ValueError(
                        f"ALE-Bench problem {problem_id} has no public seeds"
                    )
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
                            **seed_metadata,
                            "public_seed_count": len(public_seeds),
                            "public_seeds_digest": _digest_values(public_seeds),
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
        raise ValueError(
            "ALE-Bench official public absolute score must be finite and non-negative"
        )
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
        self._record_case_results = False
        self._submission_source = "response"
        self._native = None

    @property
    def name(self) -> str:
        return "ale_bench"

    def setup(self, config: dict) -> None:
        # Keep native optional dependencies out of the default Docker path.
        PROFILE = "macos-python-ahc027-v1"
        profile = config.get("execution_profile", "docker")
        if profile not in {"docker", PROFILE}:
            raise ValueError("Unsupported ALE execution profile")
        record_case_results = config.get("record_case_results", False)
        if type(record_case_results) is not bool:
            raise ValueError("ALE-Bench record_case_results must be boolean")
        if record_case_results and profile != "docker":
            raise ValueError("ALE-Bench case results require the Docker judge profile")
        # Old recipes that opted into case results also opted into workspace
        # submission. Preserve that default, but let new recipes choose separately.
        submission_source = config.get(
            "submission_source", "workspace" if record_case_results else "response"
        )
        if submission_source not in ("response", "workspace"):
            raise ValueError(
                "ALE-Bench submission_source must be 'response' or 'workspace'"
            )
        if submission_source == "workspace" and profile != "docker":
            raise ValueError(
                "ALE-Bench workspace submission requires the Docker judge profile"
            )
        if profile == "docker" and "native" in config:
            raise ValueError(
                "Native ALE settings require its explicit execution profile"
            )
        if profile == PROFILE:
            allowed = {
                "execution_profile",
                "native",
                "evaluation_mode",
                "num_workers",
                "session_duration_seconds",
                "failure_score",
                "reuse_containers",
                "record_case_results",
                "submission_source",
            }
            if set(config) - allowed:
                raise ValueError("Unsupported native ALE scorer settings")
            if (
                type(config.get("num_workers", 1)) is not int
                or config.get("num_workers", 1) != 1
            ):
                raise ValueError("Native ALE requires exactly one integer worker")
            if config.get("reuse_containers", False) is not False:
                raise ValueError("Native ALE does not reuse containers")
            duration = config.get("session_duration_seconds")
            if duration is not None and (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration <= 0
            ):
                raise ValueError(
                    "Native ALE session duration must be positive and finite"
                )
        self._native = None
        if profile == PROFILE:
            from .native import NativeALEProfile

            self._native = NativeALEProfile(config.get("native", {}))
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
        self._record_case_results = record_case_results
        self._submission_source = submission_source
        if self._native is not None and (
            self._num_workers != 1 or self._reuse_containers
        ):
            raise ValueError("Native ALE requires one worker and no container reuse")

    def score(self, task: Any, response: Any) -> ScoreResult:
        if self._submission_source == "workspace":
            files = getattr(response, "workspace_file_contents", None)
            if not isinstance(files, Mapping):
                raise TypeError("ALE-Bench response requires workspace_file_contents")
            source = files.get(ALE_WORKSPACE_SOURCE, "")
            if isinstance(source, str) and not source.strip():
                feedback = getattr(response, "metadata", {}).get("ale_feedback", {})
                outcome = feedback.get("outcome", "no_submission")
                return ScoreResult(
                    False,
                    None,
                    str(task.ground_truth),
                    None,
                    "No source submitted"
                    if outcome == "no_submission"
                    else "No eligible public candidate",
                    {"evaluation_mode": self._evaluation_mode, "outcome": outcome},
                )
            return self.score_source(task, source)
        return self._score(task, complete_source_output(response), exact_source=False)

    def score_source(self, task: Any, source: str) -> ScoreResult:
        """Submit the exact UTF-8 source from a retained workspace file."""
        if not isinstance(source, str):
            raise TypeError("ALE-Bench source must be a string")
        return self._score(
            task,
            source,
            exact_source=True,
            submission_source="workspace",
        )

    def score_exact_response(self, task: Any, source: str) -> ScoreResult:
        """Submit exact source extracted from an agent response."""
        if not isinstance(source, str):
            raise TypeError("ALE-Bench source must be a string")
        return self._score(
            task,
            source,
            exact_source=True,
            submission_source="response",
        )

    def _score(
        self,
        task: Any,
        predicted: str | None,
        *,
        exact_source: bool,
        submission_source: str | None = None,
    ) -> ScoreResult:
        expected = str(task.ground_truth)
        if not predicted or predicted.isspace():
            return ScoreResult(
                False, self._failure_score, expected, predicted, "No code produced"
            )
        session = None
        try:
            if self._native is not None:
                return self._score_native(task, predicted, exact_source=exact_source)
            if task.metadata.get("execution_profile", "docker") != "docker":
                raise ValueError("ALE task and scorer execution profiles differ")
            ale_bench, _data = _require_ale_bench()
            installed_version = _package_version()
            recorded_version = str(task.metadata["ale_bench_version"])
            if recorded_version != installed_version:
                raise RuntimeError(
                    "ALE-Bench version drift: "
                    f"loaded {installed_version}, expected {recorded_version}"
                )
            language = str(task.metadata["code_language"])
            if exact_source:
                code = predicted
                if language == "any":
                    language = "cpp20"
            else:
                code, language = _extract_code(predicted, language)
            if not code:
                raise ValueError("ALE-Bench answer contains no source code")
            source_bytes = code.encode("utf-8")
            if len(source_bytes) > 512 * 1024:
                raise ValueError(
                    "ALE-Bench answer exceeds the official 512 KiB code limit"
                )
            kwargs: dict[str, Any] = {
                "problem_id": str(task.metadata["problem_id"]),
                "lite_version": bool(task.metadata["lite_version"]),
                "num_workers": self._num_workers,
                "run_visualization_server": False,
            }
            if self._session_duration_seconds is not None:
                kwargs["session_duration"] = self._session_duration_seconds
            public_digest = task.metadata["public_seeds_digest"]
            private_digest = task.metadata["private_seeds_digest"]
            if task.metadata.get("public_seed_set") == "full":
                if self._evaluation_mode == "public":
                    kwargs["lite_version"] = False
                    private_digest = task.metadata["full_private_seeds_digest"]
                else:
                    public_digest = task.metadata["lite_public_seeds_digest"]
            _configure_docker_client_timeout()
            session = ale_bench.start(**kwargs)
            if _digest_values(session.public_seeds) != public_digest:
                raise RuntimeError(
                    "ALE-Bench public seed set changed after task loading"
                )
            if _digest_values(session._private_seeds) != private_digest:
                raise RuntimeError(
                    "ALE-Bench private seed set changed after task loading"
                )
            judge_version = str(task.metadata["judge_version"])
            if self._evaluation_mode == "public":
                result = session.public_eval(
                    code,
                    code_language=language,
                    judge_version=judge_version,
                    reuse_containers=self._reuse_containers,
                    **(
                        {"skip_local_visualization": True}
                        if self._record_case_results
                        else {}
                    ),
                )
                seed_count = int(task.metadata["public_seed_count"])
                if self._record_case_results:
                    self._check_case_results(result, seed_count)
                score, absolute_score = _public_search_reward(
                    result,
                    score_type=str(task.metadata["score_type"]),
                    public_seed_count=seed_count,
                    failure_score=self._failure_score,
                )
                metadata = {
                    "evaluation_mode": "public",
                    "absolute_score": absolute_score,
                    "absolute_score_per_seed": absolute_score / seed_count,
                    "relative_score": result.overall_relative_score,
                    "judge_result": result.overall_judge_result.value,
                    "allow_score_non_ac": bool(result.allow_score_non_ac),
                    "score_type": task.metadata["score_type"],
                }
                if self._record_case_results:
                    metadata["public_seed_count"] = seed_count
                    metadata["reported_case_count"] = len(result.case_results)
                    metadata["case_results"] = [
                        {
                            "verdict": case.judge_result.value,
                            "absolute_score": case.absolute_score,
                            "message": case.message,
                        }
                        for case in result.case_results
                    ]
            else:
                result, rank, performance = session.private_eval(
                    code,
                    code_language=language,
                    judge_version=judge_version,
                    reuse_containers=self._reuse_containers,
                )
                if self._record_case_results:
                    self._check_case_results(result, len(session._private_seeds))
                score = float(performance)
                metadata = {
                    "evaluation_mode": "private",
                    "absolute_score": result.overall_absolute_score,
                    "relative_score": result.overall_relative_score,
                    "rank": rank,
                    "performance": performance,
                    "judge_result": result.overall_judge_result.value,
                }
                if self._record_case_results:
                    metadata["private_case_count"] = len(session._private_seeds)
                    metadata["reported_case_count"] = len(result.case_results)
                    metadata["case_results"] = self._case_evidence(result)
            # Record the bytes handed to this judge, not the displayed answer.
            metadata["source_sha256"] = hashlib.sha256(source_bytes).hexdigest()
            metadata["submission_source"] = submission_source or (
                "workspace" if exact_source else "response"
            )
            if exact_source and metadata["submission_source"] == "workspace":
                metadata["submission_path"] = ALE_WORKSPACE_SOURCE
            correct = result.overall_judge_result.value == "ACCEPTED"
            return ScoreResult(
                correct, score, expected, "<submitted code>", "", metadata
            )
        except ALEBenchEvaluationError:
            raise
        except Exception as exc:
            raise ALEBenchEvaluationError(
                f"Official ALE-Bench {self._evaluation_mode} evaluation failed"
            ) from exc
        finally:
            if session is not None:
                session.close()

    @staticmethod
    def _case_evidence(result: Any) -> list[dict]:
        return [
            {
                "verdict": case.judge_result.value,
                "absolute_score": case.absolute_score,
                "execution_time": getattr(case, "execution_time", None),
            }
            for case in result.case_results
        ]

    def _check_case_results(self, result: Any, expected: int) -> None:
        cases = self._case_evidence(result)
        overall = result.overall_judge_result.value
        if len(cases) != expected:
            detail = f"{len(cases)} of {expected} expected case results"
        elif overall == "INTERNAL_ERROR" or any(
            case["verdict"] == "INTERNAL_ERROR" for case in cases
        ):
            detail = "INTERNAL_ERROR"
        elif (overall == "ACCEPTED") != all(
            case["verdict"] == "ACCEPTED" for case in cases
        ):
            detail = "a summary verdict inconsistent with the case results"
        else:
            return
        error = ALEBenchEvaluationError(
            f"Official ALE-Bench {self._evaluation_mode} judge returned {detail}"
        )
        error.case_evidence = {
            "evaluation_mode": self._evaluation_mode,
            "expected_cases": expected,
            "cases": cases,
            "judge_result": overall,
        }
        raise error

    def _score_native(self, task, predicted, *, exact_source=False):
        from .native import PROFILE

        if (
            task.metadata.get("execution_profile") != PROFILE
            or task.metadata.get("native_profile_digest") != self._native.digest
            or task.metadata["ale_bench_version"] != _package_version()
        ):
            raise ValueError("Native ALE task/provider/profile identity changed")
        if (
            task.metadata["problem_id"] != "ahc027"
            or task.metadata["code_language"] != "python"
        ):
            raise ValueError("Native ALE supports only Python ahc027 submissions")
        code = predicted if exact_source else _extract_code(predicted, "python")[0]
        response = self._native.invoke(
            "score",
            lite_version=task.metadata["lite_version"],
            code=code,
            evaluation_mode=self._evaluation_mode,
            timeout=self._session_duration_seconds or 300,
            failure_score=self._failure_score,
        )
        for key in ("public_seeds_digest", "private_seeds_digest"):
            if response[key] != task.metadata[key]:
                raise ValueError("Native ALE official seed identity changed")
        metadata = {
            **response["metadata"],
            "evaluation_mode": self._evaluation_mode,
            "execution_profile": PROFILE,
            "native_profile_digest": self._native.digest,
            "source_sha256": response["source_sha256"],
        }
        return ScoreResult(
            metadata["judge_result"] == "ACCEPTED",
            response["score"],
            str(task.ground_truth),
            "<submitted code>",
            "",
            metadata,
        )


def _native_tasks(config):
    from .native import PROFILE, NativeALEProfile

    if (
        config.get("problem_ids") != ["ahc027"]
        or config.get("code_language") != "python"
    ):
        raise ValueError(
            "Native ALE requires explicit problem_ids=[ahc027] and code_language=python"
        )
    if "judge_version" in config:
        raise ValueError(
            "Native ALE has its own Mac execution profile, not a Docker judge_version"
        )
    allowed = {
        "execution_profile",
        "native",
        "problem_ids",
        "code_language",
        "lite_version",
    }
    if set(config) - allowed:
        raise ValueError("Unsupported native ALE benchmark settings")
    lite = config.get("lite_version", True)
    if type(lite) is not bool:
        raise ValueError("Native ALE lite_version must be boolean")
    profile = NativeALEProfile(config.get("native", {}))
    response = profile.invoke("metadata", lite_version=lite)
    prompt = (
        f"{response['statement']}\n\nReturn a complete contest submission as one fenced Python "
        f"code block. Evaluation uses the explicit {PROFILE} execution profile, with a "
        f"{response['time_limit']}-second per-case wall deadline and reactive RSS limit of "
        f"{response['memory_limit']} bytes. Only standard input/output are available."
    )
    return [
        BenchmarkTask(
            task_id="ale_bench_ahc027",
            problem=prompt,
            ground_truth="<protected ALE-Bench evaluator>",
            metadata={
                "problem_id": "ahc027",
                "lite_version": lite,
                "code_language": "python",
                "judge_version": PROFILE,
                "execution_profile": PROFILE,
                "native_profile_digest": profile.digest,
                "ale_bench_version": _package_version(),
                "score_type": "minimize",
                **{
                    key: response[key]
                    for key in (
                        "public_seed_count",
                        "public_seeds_digest",
                        "private_seeds_digest",
                    )
                },
            },
        )
    ]


BenchmarkRegistry.register("ale_bench", ALEBenchBenchmark)
ScorerRegistry.register("ale_bench", ALEBenchScorer)
