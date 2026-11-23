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
from dataclasses import replace
from pathlib import Path

from alphadiana.benchmarks.ale_bench import (
    ALE_WORKSPACE_SOURCE,
    ALEBenchEvaluationError,
    ALEBenchScorer,
)
from alphadiana.harness.base import AgentResponse

SOURCE_NAME = ALE_WORKSPACE_SOURCE
MAX_SOURCE_BYTES = 512 * 1024


def validate_ale_feedback(config) -> None:
    settings = config.ale_feedback
    if settings is None:
        return
    if not isinstance(settings, dict) or set(settings) != {"rounds", "parallel_judges"}:
        raise ValueError("ale_feedback requires rounds and parallel_judges")
    if any(type(value) is not int or value < 1 for value in settings.values()):
        raise ValueError("ale_feedback limits must be positive integers")
    if (config.agent_name, config.benchmark_name, config.scorer_name) != (
        "pi",
        "ale_bench",
        "ale_bench",
    ):
        raise ValueError("ale_feedback requires Pi and the ALE benchmark and scorer")
    if (
        config.sandbox_name is not None
        or config.agent_config.get("runtime", "podman") != "podman"
        or config.agent_config.get("training") is not None
        or "tool_session" in config.agent_config
        or "workspace_output_file" in config.agent_config
    ):
        raise ValueError("ale_feedback requires the native Pi Podman runtime")
    if (
        config.benchmark_config.get("lite_version") is not False
        or config.benchmark_config.get("code_language", "cpp20") != "cpp20"
        or config.benchmark_config.get("execution_profile", "docker") != "docker"
    ):
        raise ValueError("ale_feedback requires full Docker ALE with cpp20")
    if (
        config.scorer_config.get("evaluation_mode", "private") != "private"
        or config.scorer_config.get("record_case_results") is not True
        or config.scorer_config.get("submission_source", "workspace") != "workspace"
    ):
        raise ValueError(
            "ale_feedback requires a private final scorer with exact source records"
        )
    if config.redo_all or config.task_retries or "campaign_plan" in config.metadata:
        raise ValueError(
            "ale_feedback requires fresh-task attempts without automatic replay"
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


class ALEFeedback:
    def __init__(self, config):
        validate_ale_feedback(config)
        self.round_count = config.ale_feedback["rounds"]
        self._judge_slots = threading.BoundedSemaphore(
            config.ale_feedback["parallel_judges"]
        )
        self._public = ALEBenchScorer()
        self._public.setup({**config.scorer_config, "evaluation_mode": "public"})

    def _judge(self, score, task, submission, *, split, report, cancel_event):
        delays = iter((1, 5, 10))
        attempt_key = f"{split}_attempts"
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
                report.setdefault(attempt_key, []).append(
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
                    report.setdefault(attempt_key, []).append(
                        {"judge_result": result.metadata["judge_result"]}
                    )
                return result

    def solve(self, agent, task, public_task, *, cancel_event=None):
        if task.metadata["public_seed_count"] != 50:
            raise ValueError("ALE feedback requires all 50 official public cases")
        report = {"rounds": []}
        snapshots = {}
        usage = {}
        best = None
        latest_feedback = ""
        response = AgentResponse(answer=None)
        statement = public_task.problem.replace(
            "\n\nReturn a complete contest submission as a single fenced code block. ",
            "\n\n",
            1,
        )
        try:
            with tempfile.TemporaryDirectory(prefix="diana-ale-feedback-") as directory:
                work = Path(directory)
                for number in range(1, self.round_count + 1):
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("ALE feedback was cancelled between rounds")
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
                            attachments=public_task.attachments if number == 1 else {},
                        ),
                        retained_workspace=work,
                    )
                    for key, value in response.token_usage.items():
                        if type(value) in (int, float):
                            usage[key] = usage.get(key, 0) + value
                    if response.finish_reason not in {"stop", "completed", "length"}:
                        raise RuntimeError("Pi did not complete the current ALE round")
                    entry = {
                        "round": number,
                        "finish_reason": response.finish_reason,
                        "token_usage": response.token_usage,
                        "wall_time_sec": response.wall_time_sec,
                        "native": response.response_json,
                    }
                    report["rounds"].append(entry)
                    source = _candidate(work)
                    if source is None:
                        entry["outcome"] = "no_submission"
                        latest_feedback = (
                            "\n\nThe previous round produced no solution.cpp."
                        )
                        continue
                    snapshots[f"round-{number}/solution.cpp"] = source
                    entry["source_sha256"] = hashlib.sha256(
                        source.encode("utf-8")
                    ).hexdigest()
                    judged = self._judge(
                        self._public.score_source,
                        task,
                        source,
                        split="public",
                        report=entry,
                        cancel_event=cancel_event,
                    )
                    entry["public"] = judged.metadata
                    score = _selection_score(
                        judged.metadata, task.metadata["score_type"]
                    )
                    if score is not None and (best is None or score > best[0]):
                        best = (score, number, source)
                    cases = [
                        {**case, "message": (case["message"] or "")[:400]}
                        for case in judged.metadata["case_results"]
                    ]
                    latest_feedback = (
                        "\n\nPrevious official public results (seeds 0–49): "
                        + json.dumps(cases, ensure_ascii=False)
                    )
        except Exception as exc:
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

    def score_final(self, scorer, task, response, *, cancel_event=None):
        report = response.metadata["ale_feedback"]
        try:
            return self._judge(
                scorer.score,
                task,
                response,
                split="private",
                report=report,
                cancel_event=cancel_event,
            )
        except Exception as exc:
            if getattr(exc, "case_evidence", None) is not None:
                report["judge_error"] = exc.case_evidence
            exc.partial_response = response
            raise
