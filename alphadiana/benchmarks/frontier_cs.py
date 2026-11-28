"""SkyDiscover Frontier-CS algorithmic tasks backed by the official judge API."""

from __future__ import annotations

import hashlib
import math
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
import yaml
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import ScorerRegistry

from ._source_output import complete_source_output
from .skydiscover.problems import verify_source_checkout

_NAME = "frontier_cs"
_SKY_TASK = Path("benchmarks/frontier-cs-eval")
_PROBLEMS = Path("algorithmic/problems")
_PROBLEM_ID = re.compile(r"0|[1-9][0-9]*")
_CPP_FENCE = re.compile(r"```(?:cpp|c\+\+|cxx|cc)?[ \t]*\r?\n(.*?)```", re.I | re.S)


def _read_text(root: Path, relative_path: Path) -> str:
    path = (root / relative_path).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError(
            f"Frontier-CS asset escapes the pinned checkout: {relative_path}"
        )
    return path.read_text(encoding="utf-8")


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class FrontierCSBenchmark(Benchmark):
    """Bind each selected C++ task to its official public statement and SkyDiscover seed."""

    name = _NAME

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        required = {
            "repository_path",
            "revision",
            "frontier_repository_path",
            "frontier_revision",
            "problem_ids",
        }
        if set(config) != required:
            raise ValueError(
                f"Frontier-CS benchmark configuration requires {sorted(required)}"
            )
        sky, sky_revision = verify_source_checkout(
            config["repository_path"], config["revision"]
        )
        frontier, frontier_revision = verify_source_checkout(
            config["frontier_repository_path"], config["frontier_revision"]
        )
        ids = config["problem_ids"]
        if (
            not isinstance(ids, list)
            or not ids
            or any(
                type(value) not in {str, int} or not _PROBLEM_ID.fullmatch(str(value))
                for value in ids
            )
        ):
            raise ValueError(
                "Frontier-CS problem_ids must be a nonempty list of numeric IDs"
            )
        ids = [str(value) for value in ids]
        if len(set(ids)) != len(ids):
            raise ValueError("Frontier-CS problem_ids must be unique")

        config_text = _read_text(sky, _SKY_TASK / "config.yaml")
        template = yaml.safe_load(config_text)["prompt"]["system_message"]
        if not isinstance(template, str) or "{problem_statement}" not in template:
            raise ValueError(
                "SkyDiscover Frontier-CS prompt must contain a problem statement slot"
            )
        seed = _read_text(sky, _SKY_TASK / "initial_program.cpp")
        tasks = []
        for problem_id in ids:
            problem_dir = _PROBLEMS / problem_id
            statement = _read_text(frontier, problem_dir / "statement.txt")
            if not statement.strip():
                raise ValueError(
                    f"Frontier-CS problem {problem_id} has an empty statement"
                )
            constraints = yaml.safe_load(
                _read_text(frontier, problem_dir / "config.yaml")
            )
            limits = "\n".join(
                f"{key.capitalize()} limit: {constraints[key]}"
                for key in ("time", "memory")
                if key in constraints
            )
            constraint_text = (
                "See the input and output constraints in the problem statement."
            )
            if limits:
                constraint_text += f"\n{limits}"
            prompt = template.replace("{problem_constraints}", constraint_text)
            prompt = prompt.replace("{problem_statement}", statement.strip())
            prompt += f"\n\nSkyDiscover seed program:\n```cpp\n{seed.rstrip()}\n```"
            tasks.append(
                BenchmarkTask(
                    task_id=f"{_NAME}_{problem_id}",
                    problem=prompt,
                    ground_truth="<official Frontier-CS judge>",
                    metadata={
                        "problem_id": problem_id,
                        "revision": sky_revision,
                        "frontier_revision": frontier_revision,
                        "statement_sha256": _digest(statement),
                        "seed_sha256": _digest(seed),
                        "config_sha256": _digest(config_text),
                    },
                )
            )
        return tasks

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return public_text_task(task)

    def default_scorer(self) -> str:
        return _NAME


class FrontierCSEvaluationError(RuntimeError):
    """A Frontier-CS judge failure with no attributable measurement."""

    error_type = "verifier_error"


class FrontierCSScorer(Scorer):
    """Submit C++ to an already running official Frontier-CS algorithmic judge."""

    name = _NAME

    @classmethod
    def resolve_config(cls, config: dict) -> dict:
        unknown = set(config) - {"judge_url", "timeout_seconds", "poll_interval"}
        if unknown:
            raise ValueError(f"Unknown Frontier-CS scorer settings: {sorted(unknown)}")
        url = config.get("judge_url")
        if not isinstance(url, str):
            raise ValueError("Frontier-CS requires an explicit judge_url")
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "Expected an HTTP(S) judge_url without credentials, query or fragment"
            )
        resolved = {"judge_url": url.rstrip("/")}
        for key, default in (("timeout_seconds", 300), ("poll_interval", 2)):
            value = config.get(key, default)
            if (
                type(value) not in {int, float}
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"Frontier-CS {key} must be positive and finite")
            resolved[key] = value
        return resolved

    def setup(self, config: dict) -> None:
        effective = self.resolve_config(config)
        self._url = effective["judge_url"]
        self._timeout = effective["timeout_seconds"]
        self._poll_interval = effective["poll_interval"]

    def _request(
        self, method: str, path: str, *, timeout: float, **kwargs
    ) -> requests.Response:
        try:
            response = requests.request(
                method,
                f"{self._url}{path}",
                timeout=timeout,
                allow_redirects=False,
                **kwargs,
            )
        except requests.RequestException as exc:
            raise FrontierCSEvaluationError(
                f"Frontier-CS {method} {path} request failed"
            ) from exc
        if response.status_code != 200:
            raise FrontierCSEvaluationError(
                f"Frontier-CS {method} {path} returned HTTP {response.status_code}"
            )
        return response

    def score_contract(self) -> dict:
        return {
            "schema_version": 1,
            "kind": "continuous",
            "primary_metric": "combined_score",
        }

    def validate_task(self, task: BenchmarkTask) -> None:
        problem_id = task.metadata["problem_id"]
        response = self._request(
            "GET", f"/problem/{problem_id}/statement", timeout=min(self._timeout, 10)
        )
        statement = (
            response.content.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        )
        if _digest(statement) != task.metadata["statement_sha256"]:
            raise FrontierCSEvaluationError(
                f"Frontier-CS judge statement for {problem_id} differs from the pinned checkout"
            )

    def _judge(self, problem_id: str, source: str) -> tuple[int, dict]:
        deadline = time.monotonic() + self._timeout
        response = self._request(
            "POST",
            "/submit",
            timeout=min(self._timeout, 30),
            json={"pid": problem_id, "lang": "cpp", "code": source},
        )
        submission_id = _response_mapping(response).get("sid")
        if type(submission_id) is not int or submission_id < 0:
            raise FrontierCSEvaluationError(
                "Frontier-CS judge did not return a valid submission ID"
            )
        while (remaining := deadline - time.monotonic()) > 0:
            response = self._request(
                "GET", f"/result/{submission_id}", timeout=min(remaining, 10)
            )
            result = _response_mapping(response)
            status = result.get("status")
            if status in ("done", "error"):
                return submission_id, result
            if status not in ("queued", "running"):
                raise FrontierCSEvaluationError(
                    f"Frontier-CS submission {submission_id} has an unknown judge status"
                )
            time.sleep(min(self._poll_interval, max(0.0, deadline - time.monotonic())))
        raise FrontierCSEvaluationError(
            f"Frontier-CS submission {submission_id} did not finish"
        )

    def score(self, task: BenchmarkTask, response) -> ScoreResult:
        predicted = complete_source_output(response) or ""
        match = _CPP_FENCE.search(predicted)
        source = (
            (match.group(1) if match else predicted)
            .replace("// EVOLVE-BLOCK-START", "")
            .replace("// EVOLVE-BLOCK-END", "")
            .strip()
        )
        if not source:
            return self._result(
                task,
                0.0,
                "No C++ source submitted",
                {
                    "candidate_error": "No C++ source submitted",
                    "judge_status": "not_submitted",
                },
            )
        submission_id, result = self._judge(task.metadata["problem_id"], source)
        metadata = {
            **task.metadata,
            "submission_id": submission_id,
            "source_sha256": _digest(source),
            "judge_status": result["status"],
        }
        if result["status"] == "error":
            error = result.get("error")
            # The official judge encloses candidate, checker and runtime errors
            # in the same status. Recognize compiler diagnostics sourced from
            # the candidate; other errors do not supply a candidate score.
            if (
                isinstance(error, str)
                and error.startswith("Error: compile failed: ")
                and (
                    re.search(r"(?m)^.*:\d+(?::\d+)?: (?:fatal )?error:", error)
                    or "undefined reference to" in error
                )
            ):
                metadata["candidate_error"] = "Compilation failed"
                return self._result(task, 0.0, "Compilation failed", metadata)
            raise FrontierCSEvaluationError(
                f"Frontier-CS submission {submission_id} encountered a judge error"
            )
        score, passed, cases = (
            result.get("score"),
            result.get("passed"),
            result.get("cases"),
        )
        if (
            type(score) not in {int, float}
            or not math.isfinite(score)
            or type(passed) is not bool
        ):
            raise FrontierCSEvaluationError(
                f"Frontier-CS submission {submission_id} returned malformed score or verdict"
            )
        if not isinstance(cases, list) or not cases:
            raise FrontierCSEvaluationError(
                f"Frontier-CS submission {submission_id} returned no judged cases"
            )
        metadata["case_count"] = len(cases)
        unbounded = result.get("scoreUnbounded", score)
        if type(unbounded) in {int, float} and math.isfinite(unbounded):
            metadata["score_unbounded"] = float(unbounded)
        metadata["passed"] = passed
        return self._result(
            task, float(score), "Frontier-CS official judge result", metadata
        )

    def _result(
        self, task: BenchmarkTask, score: float, rationale: str, metadata: dict
    ) -> ScoreResult:
        metrics = {"combined_score": score}
        if "score_unbounded" in metadata:
            metrics["score_unbounded"] = metadata.pop("score_unbounded")
        return ScoreResult(
            correct=None,
            score=score,
            expected=task.ground_truth,
            predicted="<submitted source>" if "submission_id" in metadata else None,
            rationale=rationale,
            metadata={
                **metadata,
                "score_contract": self.score_contract(),
                "metrics": metrics,
            },
        )


def _response_mapping(response: requests.Response) -> dict:
    try:
        body = response.json()
    except ValueError as exc:
        raise FrontierCSEvaluationError(
            "Frontier-CS judge returned invalid JSON"
        ) from exc
    if not isinstance(body, dict):
        raise FrontierCSEvaluationError(
            "Frontier-CS judge response must be a JSON object"
        )
    return body


BenchmarkRegistry.register(_NAME, FrontierCSBenchmark)
ScorerRegistry.register(_NAME, FrontierCSScorer)
