"""Public ALE feedback rounds managed by the Diana runner."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import tempfile
import threading
import time
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from alphadiana.benchmarks.ale.ale_bench import (
    ALE_WORKSPACE_SOURCE,
    ALEBenchEvaluationError,
    ALEBenchScorer,
)
from alphadiana.benchmarks._source_output import select_complete_source
from alphadiana.harness.base import AgentResponse

SOURCE_NAME = ALE_WORKSPACE_SOURCE
MAX_SOURCE_BYTES = 512 * 1024
_FINAL_REASONS = {"", "stop", "completed", "length"}
_ROUND_FIELDS = {"round", "finish_reason", "token_usage", "wall_time_sec"}
_PUBLIC_FIELDS = {
    "evaluation_mode",
    "absolute_score",
    "judge_result",
    "allow_score_non_ac",
    "score_type",
    "public_seed_count",
    "case_results",
    "source_sha256",
}
_CASE_FIELDS = {"verdict", "absolute_score", "message"}
_PUBLIC_VERDICTS = {
    "ACCEPTED",
    "COMPILATION_ERROR",
    "WRONG_ANSWER",
    "RUNTIME_ERROR",
    "TIME_LIMIT_EXCEEDED",
    "MEMORY_LIMIT_EXCEEDED",
    "OUTPUT_LIMIT_EXCEEDED",
}


def validate_ale_feedback(config) -> None:
    settings = config.ale_feedback
    if settings is None:
        return
    limits = {"rounds", "parallel_judges"}
    if (
        not isinstance(settings, dict)
        or not limits <= settings.keys()
        or (
            settings.keys()
            - limits
            - {"resume_prefix", "solution_start", "initial_solution"}
        )
    ):
        raise ValueError("ale_feedback requires rounds and parallel_judges")
    if any(type(settings[key]) is not int or settings[key] < 1 for key in limits):
        raise ValueError("ale_feedback limits must be positive integers")
    if settings.get("solution_start", "original") not in {"original", "best"}:
        raise ValueError("ALE solution_start must be original or best")
    if config.agent_name not in {"pi", "deepseek_harness", "opencode"} or (
        config.benchmark_name,
        config.scorer_name,
    ) != (
        "ale_bench",
        "ale_bench",
    ):
        raise ValueError(
            "ale_feedback requires Pi, DeepSeek Harness or OpenCode "
            "and the ALE benchmark and scorer"
        )
    expected_source = "response" if config.agent_name == "opencode" else "workspace"
    if config.agent_name == "opencode":
        if config.agent_config.get("opencode_version") != "2.4.1":
            raise ValueError("OpenCode ALE feedback requires version 2.4.1")
        if config.agent_config.get("fresh_session") is not True:
            raise ValueError("OpenCode ALE feedback requires fresh_session=true")
        if (
            config.agent_config.get("persistent_memory") is True
            or config.agent_config.get("memory_enabled") is True
            or "workspace_output_file" in config.agent_config
        ):
            raise ValueError(
                "OpenCode ALE feedback requires no cross-round solver memory "
                "or output capture"
            )
    if (
        config.sandbox_name is not None
        or config.agent_config.get("runtime", "podman") != "podman"
        or config.agent_config.get("training") is not None
        or "tool_session" in config.agent_config
        or "workspace_output_file" in config.agent_config
    ):
        raise ValueError("ale_feedback requires a native Podman solver")
    if (
        (
            config.benchmark_config.get("lite_version", True) is not False
            and config.benchmark_config.get("public_seed_set") != "full"
        )
        or config.benchmark_config.get("code_language", "cpp20") != "cpp20"
        or config.benchmark_config.get("execution_profile", "docker") != "docker"
    ):
        raise ValueError(
            "ale_feedback requires Docker ALE with cpp20 and the full public seed set"
        )
    if (
        config.scorer_config.get("evaluation_mode", "private") != "private"
        or config.scorer_config.get("record_case_results") is not True
        or config.scorer_config.get("submission_source", "workspace") != expected_source
    ):
        raise ValueError(
            "ale_feedback requires a private final scorer with exact source records "
            f"and submission_source={expected_source}"
        )
    if config.redo_all or config.task_retries or "campaign_plan" in config.metadata:
        raise ValueError(
            "ale_feedback requires fresh-task attempts without automatic replay"
        )
    if "initial_solution" in settings:
        if settings.get("solution_start") != "best":
            raise ValueError("ALE initial_solution requires solution_start=best")
        initial = settings["initial_solution"]
        _validate_initial_solution(
            initial,
            submission_source=expected_source,
        )
        if config.num_samples != 1 or config.benchmark_config.get("problem_ids") != [
            initial["task_id"].removeprefix("ale_bench_")
        ]:
            raise ValueError(
                "ALE initial_solution requires one matching task and sample"
            )
    if "resume_prefix" in settings:
        prefix = settings["resume_prefix"]
        _validate_prefix(
            prefix,
            rounds=settings["rounds"],
            submission_source=expected_source,
        )
        problem = prefix["task_id"].removeprefix("ale_bench_")
        if config.num_samples != 1 or config.benchmark_config.get("problem_ids") != [
            problem
        ]:
            raise ValueError(
                "ALE resume_prefix requires one explicitly matching task and sample"
            )


def _candidate(workspace: Path) -> str | None:
    try:
        fd = os.open(
            workspace / SOURCE_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        )
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as handle:
        result = os.fstat(handle.fileno())
        if not stat.S_ISREG(result.st_mode) or result.st_size > MAX_SOURCE_BYTES:
            raise ValueError(
                "ALE solution.cpp must be a regular file no larger than 512 KiB"
            )
        content = handle.read(MAX_SOURCE_BYTES + 1)
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("ALE solution.cpp exceeds the official source limit")
    return content.decode("utf-8") if content.strip() else None


def _response_source(response: AgentResponse) -> str | None:
    raw = str(getattr(response, "raw_output", "") or "")
    answer = getattr(response, "answer", None)
    source = select_complete_source(raw, "cpp") if raw.strip() else answer
    if source is None:
        return None
    if not isinstance(source, str):
        raise ValueError("ALE OpenCode source must be a string")
    source = source.strip()
    if not source:
        return None
    try:
        content = source.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError("ALE OpenCode source must be UTF-8") from exc
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("ALE OpenCode source exceeds the official source limit")
    return source


def _selection_score(report, direction):
    allowed = report["judge_result"] == "ACCEPTED" or report["allow_score_non_ac"]
    if not allowed or not any(
        case["verdict"] == "ACCEPTED" for case in report["case_results"]
    ):
        return None
    score = report["absolute_score"]
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not math.isfinite(score)
    ):
        raise ValueError("Invalid eligible public score")
    if direction == "maximize":
        return score
    if direction == "minimize":
        return -score
    raise ValueError("Unsupported ALE score direction")


def _finite_number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def _require_public_round(
    public,
    source_digest,
    *,
    task=None,
    submission_source="workspace",
):
    if (
        not isinstance(public, dict)
        or not _PUBLIC_FIELDS <= public.keys()
        or (
            public.keys()
            - _PUBLIC_FIELDS
            - {"reported_case_count", "submission_source"}
        )
    ):
        raise ValueError("ALE resume_prefix requires a projected public judge receipt")
    seed_count = 50 if task is None else task.metadata["public_seed_count"]
    verdict = public["judge_result"]
    direction = public["score_type"]
    if (
        public["evaluation_mode"] != "public"
        or public.get("submission_source", "workspace") != submission_source
        or public["source_sha256"] != source_digest
        or type(public["allow_score_non_ac"]) is not bool
        or type(public["public_seed_count"]) is not int
        or public["public_seed_count"] != seed_count
        or (
            "reported_case_count" in public
            and (
                type(public["reported_case_count"]) is not int
                or public["reported_case_count"] != seed_count
            )
        )
        or not _finite_number(public["absolute_score"])
        or direction not in ("maximize", "minimize")
        or (task is not None and direction != task.metadata["score_type"])
        or not isinstance(verdict, str)
        or verdict not in _PUBLIC_VERDICTS
    ):
        raise ValueError(
            "ALE resume_prefix public judge receipt does not match the source or task"
        )
    cases = public["case_results"]
    if (
        not isinstance(cases, list)
        or len(cases) != seed_count
        or any(
            not isinstance(case, dict)
            or case.keys() != _CASE_FIELDS
            or not isinstance(case["verdict"], str)
            or case["verdict"] not in _PUBLIC_VERDICTS
            or not _finite_number(case["absolute_score"])
            or (case["message"] is not None and not isinstance(case["message"], str))
            for case in cases
        )
    ):
        raise ValueError("ALE resume_prefix requires all official public case results")
    if (verdict == "ACCEPTED") != all(case["verdict"] == "ACCEPTED" for case in cases):
        raise ValueError(
            "ALE resume_prefix public verdict disagrees with its case results"
        )


def _validate_prefix(
    prefix,
    *,
    rounds,
    task=None,
    submission_source="workspace",
):
    if not isinstance(prefix, dict) or prefix.keys() != {
        "task_id",
        "rounds",
        "sources",
    }:
        raise ValueError("ALE resume_prefix requires task_id, rounds and sources")
    task_id = prefix["task_id"]
    if (
        not isinstance(task_id, str)
        or not task_id.startswith("ale_bench_")
        or (task is not None and task_id != task.task_id)
    ):
        raise ValueError("ALE resume_prefix task_id does not match the official task")
    entries, sources = prefix["rounds"], prefix["sources"]
    if (
        not isinstance(entries, list)
        or not 1 <= len(entries) < rounds
        or not isinstance(sources, dict)
    ):
        raise ValueError("ALE resume_prefix must leave at least one round pending")
    expected_sources = set()
    for number, entry in enumerate(entries, 1):
        if (
            not isinstance(entry, dict)
            or not _ROUND_FIELDS <= entry.keys()
            or type(entry["round"]) is not int
            or entry["round"] != number
            or not isinstance(entry["finish_reason"], str)
            or entry["finish_reason"] not in _FINAL_REASONS
            or not _finite_number(entry["wall_time_sec"])
            or entry["wall_time_sec"] < 0
            or not isinstance(entry["token_usage"], dict)
            or any(
                not isinstance(key, str) or not _finite_number(value) or value < 0
                for key, value in entry["token_usage"].items()
            )
        ):
            raise ValueError("ALE resume_prefix requires contiguous completed rounds")
        if (
            entry.keys() == _ROUND_FIELDS | {"outcome"}
            and entry["outcome"] == "no_submission"
        ):
            continue
        if entry.keys() != _ROUND_FIELDS | {"source_sha256", "public"}:
            raise ValueError(
                "ALE resume_prefix round must record no submission or a public judgment"
            )
        expected_sources.add(str(number))
        source = sources.get(str(number))
        if not isinstance(source, str) or not source.strip():
            raise ValueError(
                "ALE resume_prefix requires submitted source for every judged round"
            )
        try:
            content = source.encode("utf-8")
        except UnicodeError as exc:
            raise ValueError("ALE resume_prefix source must be UTF-8") from exc
        source_digest = hashlib.sha256(content).hexdigest()
        if len(content) > MAX_SOURCE_BYTES or source_digest != entry["source_sha256"]:
            raise ValueError(
                "ALE resume_prefix source size or digest does not match the judgment"
            )
        _require_public_round(
            entry["public"],
            source_digest,
            task=task,
            submission_source=submission_source,
        )
    if sources.keys() != expected_sources:
        raise ValueError("ALE resume_prefix has unexpected source files")


def _validate_initial_solution(
    initial,
    *,
    task=None,
    submission_source="workspace",
):
    """Accept only exact source bytes paired with eligible public judge evidence."""
    if not isinstance(initial, dict) or initial.keys() != {
        "task_id",
        "source",
        "public",
    }:
        raise ValueError(
            "ALE initial_solution requires task_id, source and public evidence"
        )
    task_id, source = initial["task_id"], initial["source"]
    if (
        not isinstance(task_id, str)
        or not task_id.startswith("ale_bench_")
        or (task is not None and task_id != task.task_id)
        or not isinstance(source, str)
        or not source.strip()
    ):
        raise ValueError("ALE initial solution does not match its task or source")
    content = source.encode("utf-8")
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("ALE initial solution exceeds the official source limit")
    public = initial["public"]
    _require_public_round(
        public,
        hashlib.sha256(content).hexdigest(),
        task=task,
        submission_source=submission_source,
    )
    if _selection_score(public, public["score_type"]) is None:
        raise ValueError("ALE initial solution must have an eligible public score")


def _public_feedback(report):
    if report is None:
        return "\n\nThe previous round produced no solution.cpp."
    cases = [
        {
            "verdict": case["verdict"],
            "absolute_score": case["absolute_score"],
            "message": (case["message"] or "")[:400],
        }
        for case in report["case_results"]
    ]
    return "\n\nPrevious official public results (seeds 0–49): " + json.dumps(
        cases, ensure_ascii=False
    )


def _add_usage(usage, tokens):
    for key, value in tokens.items():
        if type(value) in (int, float):
            usage[key] = usage.get(key, 0) + value


def _round_state(entry, source, direction, best):
    public = entry.get("public")
    if source is not None:
        score = _selection_score(public, direction)
        if score is not None and (best is None or score > best[0]):
            best = (score, entry["round"], source)
    return best, _public_feedback(public)


def _record_progress(progress, phase, number, total, report):
    if progress is not None:
        rounds = report["rounds"]
        progress.update(
            phase,
            current_round=number,
            total_rounds=total,
            completed_rounds=sum(
                "public" in entry or entry.get("outcome") == "no_submission"
                for entry in rounds
            ),
            completed_public_rounds=sum("public" in entry for entry in rounds),
        )


class ALEFeedback:
    def __init__(self, config):
        validate_ale_feedback(config)
        self._submission_source = (
            "response" if config.agent_name == "opencode" else "workspace"
        )
        self.round_count = config.ale_feedback["rounds"]
        self._resume_prefix = deepcopy(config.ale_feedback.get("resume_prefix"))
        self._solution_start = config.ale_feedback.get("solution_start", "original")
        self._initial_solution = deepcopy(config.ale_feedback.get("initial_solution"))
        self._judge_slots = threading.BoundedSemaphore(
            config.ale_feedback["parallel_judges"]
        )
        self._public = ALEBenchScorer()
        self._public.setup({**config.scorer_config, "evaluation_mode": "public"})

    def _judge(self, score, task, submission, *, split, attempts, cancel_event):
        delays = iter((1, 5, 10))
        while True:
            try:
                with self._judge_slots:
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError(
                            f"ALE feedback was cancelled before {split} evaluation"
                        )
                    result = score(task, submission)
            except ALEBenchEvaluationError as exc:
                evidence = getattr(exc, "case_evidence", None)
                if not evidence or evidence.get("evaluation_mode") != split:
                    raise
                if evidence.get("judge_result") != "INTERNAL_ERROR" and not any(
                    case["verdict"] == "INTERNAL_ERROR" for case in evidence["cases"]
                ):
                    raise
                delay = next(delays, None)
                attempts.append(
                    {"judge_result": "INTERNAL_ERROR", "retry_delay_seconds": delay}
                )
                if delay is None:
                    raise
                if cancel_event is None:
                    time.sleep(delay)
                elif cancel_event.wait(delay):
                    raise RuntimeError(
                        f"ALE feedback was cancelled during {split} retry"
                    ) from exc
            else:
                if "judge_result" in result.metadata:
                    attempts.append({"judge_result": result.metadata["judge_result"]})
                return result

    def solve(self, agent, task, public_task, *, cancel_event=None, progress=None):
        if task.metadata["public_seed_count"] != 50:
            raise ValueError("ALE feedback requires all 50 official public cases")
        is_opencode = self._submission_source == "response"
        public_attempts = {}
        report = {"rounds": [], "public_attempts": public_attempts}
        snapshots = {}
        usage = {}
        best = None
        latest_feedback = ""
        direction = task.metadata["score_type"]
        resume_source = None
        latest_source = None
        continuation_best = None
        if self._solution_start == "best":
            report["solution_start"] = "best"
        if self._initial_solution is not None:
            initial = self._initial_solution
            _validate_initial_solution(
                initial,
                task=task,
                submission_source=self._submission_source,
            )
            public = initial["public"]
            continuation_best = (
                _selection_score(public, direction),
                initial["source"],
                public,
            )
            report["initial_source_sha256"] = public["source_sha256"]

        def retain_public_best(entry, source):
            nonlocal continuation_best
            public = entry.get("public")
            if source is None or public is None:
                return
            reward = _selection_score(public, direction)
            if reward is not None and (
                continuation_best is None or reward > continuation_best[0]
            ):
                continuation_best = (reward, source, public)

        if self._resume_prefix is not None:
            _validate_prefix(
                self._resume_prefix,
                rounds=self.round_count,
                task=task,
                submission_source=self._submission_source,
            )
            report["rounds"] = deepcopy(self._resume_prefix["rounds"])
            report["resumed_rounds"] = len(report["rounds"])
            for entry in report["rounds"]:
                resume_source = self._resume_prefix["sources"].get(str(entry["round"]))
                if resume_source is not None:
                    snapshots[f"round-{entry['round']}/solution.cpp"] = resume_source
                _add_usage(usage, entry["token_usage"])
                best, latest_feedback = _round_state(
                    entry, resume_source, direction, best
                )
                retain_public_best(entry, resume_source)
        response = AgentResponse(answer=None)
        number = len(report["rounds"]) + 1
        statement = public_task.problem.replace(
            "\n\nReturn a complete contest submission as a single fenced code block. ",
            "\n\n",
            1,
        )
        try:
            with tempfile.TemporaryDirectory(prefix="diana-ale-feedback-") as directory:
                work = Path(directory)
                if resume_source is not None:
                    (work / SOURCE_NAME).write_bytes(resume_source.encode("utf-8"))
                for number in range(len(report["rounds"]) + 1, self.round_count + 1):
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("ALE feedback was cancelled between rounds")
                    if self._solution_start == "best":
                        # Inherited source is input context, never an extra solve
                        # or an entry in this block's public/private selection.
                        if continuation_best is None:
                            (work / SOURCE_NAME).unlink(missing_ok=True)
                            latest_feedback = ""
                        else:
                            _, seed_source, seed_public = continuation_best
                            (work / SOURCE_NAME).write_bytes(
                                seed_source.encode("utf-8")
                            )
                            latest_feedback = _public_feedback(seed_public)
                    _record_progress(
                        progress, "solver", number, self.round_count, report
                    )
                    if is_opencode:
                        prompt = (
                            statement
                            + "\n\nReturn the complete C++20 submission in one "
                            "fenced ```cpp code block. Revise the previous source "
                            "using only the public feedback." + latest_feedback
                        )
                        inherited_source = (
                            continuation_best[1]
                            if self._solution_start == "best"
                            and continuation_best is not None
                            else latest_source
                            if self._solution_start == "original"
                            else None
                        )
                        if inherited_source is not None:
                            prompt += (
                                "\n\nPrevious complete solution.cpp:\n"
                                + inherited_source
                            )
                        task_round = replace(
                            public_task,
                            problem=prompt,
                            attachments=public_task.attachments if number == 1 else {},
                        )
                        response = agent.solve(task_round)
                    else:
                        prompt = (
                            statement
                            + "\n\nWrite the complete C++20 submission to solution.cpp. "
                            "Inspect the existing source before revising it."
                            + latest_feedback
                        )
                        response = agent._solve(
                            replace(
                                public_task,
                                problem=prompt,
                                attachments=public_task.attachments
                                if number == 1
                                else {},
                            ),
                            retained_workspace=work,
                        )
                    _add_usage(usage, response.token_usage)
                    if response.finish_reason not in _FINAL_REASONS:
                        raise RuntimeError(
                            "Solver did not complete the current ALE round"
                        )
                    entry = {
                        "round": number,
                        "finish_reason": response.finish_reason,
                        "token_usage": response.token_usage,
                        "wall_time_sec": response.wall_time_sec,
                        "native": response.response_json,
                    }
                    report["rounds"].append(entry)
                    source = (
                        _response_source(response) if is_opencode else _candidate(work)
                    )
                    if source is None:
                        entry["outcome"] = "no_submission"
                    else:
                        # Preserve this source as partial evidence even if judging fails.
                        snapshots[f"round-{number}/solution.cpp"] = source
                        entry["source_sha256"] = hashlib.sha256(
                            source.encode("utf-8")
                        ).hexdigest()
                        _record_progress(
                            progress, "public", number, self.round_count, report
                        )
                        public_score = (
                            self._public.score_exact_response
                            if self._submission_source == "response"
                            else self._public.score_source
                        )
                        judged = self._judge(
                            public_score,
                            task,
                            source,
                            split="public",
                            attempts=public_attempts.setdefault(str(number), []),
                            cancel_event=cancel_event,
                        )
                        entry["public"] = judged.metadata
                    best, latest_feedback = _round_state(entry, source, direction, best)
                    retain_public_best(entry, source)
                    latest_source = source
                    _record_progress(
                        progress, "round_completed", number, self.round_count, report
                    )
        except Exception as exc:
            _record_progress(progress, "error", number, self.round_count, report)
            partial = getattr(exc, "partial_response", response)
            if getattr(exc, "case_evidence", None) is not None:
                report["judge_error"] = exc.case_evidence
            exc.partial_response = replace(
                partial,
                metadata={**partial.metadata, "ale_feedback": report},
                workspace_file_contents=snapshots,
                token_usage=usage or partial.token_usage,
            )
            raise
        selected = None
        if best is not None:
            report["outcome"] = "selected"
            report["selected_round"] = best[1]
            selected = best[2]
            snapshots[SOURCE_NAME] = selected
        else:
            report["outcome"] = (
                "no_eligible_public_candidate" if snapshots else "no_submission"
            )
        return replace(
            response,
            answer=selected,
            token_usage=usage,
            metadata={**response.metadata, "ale_feedback": report},
            workspace_file_contents=snapshots,
            wall_time_sec=sum(entry["wall_time_sec"] for entry in report["rounds"]),
        )

    def score_final(self, scorer, task, response, *, cancel_event=None, progress=None):
        report = response.metadata["ale_feedback"]
        try:
            _record_progress(
                progress, "private", self.round_count, self.round_count, report
            )
            if (
                self._submission_source == "response"
                and isinstance(response.answer, str)
                and response.answer.strip()
            ):
                result = self._judge(
                    scorer.score_exact_response,
                    task,
                    response.answer,
                    split="private",
                    attempts=report.setdefault("private_attempts", []),
                    cancel_event=cancel_event,
                )
            else:
                submission = (
                    replace(response, answer=None, raw_output="")
                    if self._submission_source == "response"
                    else response
                )
                result = self._judge(
                    scorer.score,
                    task,
                    submission,
                    split="private",
                    attempts=report.setdefault("private_attempts", []),
                    cancel_event=cancel_event,
                )
            _record_progress(
                progress,
                "private_completed",
                self.round_count,
                self.round_count,
                report,
            )
            return result
        except Exception as exc:
            _record_progress(
                progress, "error", self.round_count, self.round_count, report
            )
            if getattr(exc, "case_evidence", None) is not None:
                report["judge_error"] = exc.case_evidence
            exc.partial_response = response
            raise
