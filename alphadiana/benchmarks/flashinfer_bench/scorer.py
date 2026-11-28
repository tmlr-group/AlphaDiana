"""Official FlashInfer scoring with explicit missing/ambiguous result accounting."""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import math
import re
import threading
import time

from alphadiana.data_preprocess.flashinfer import digest
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer

_INCORRECT = {"INCORRECT_SHAPE", "INCORRECT_DTYPE", "INCORRECT_NUMERICAL"}
logger = logging.getLogger(__name__)


def _encode_artifact(value, path, nonfinite):
    """Represent non-finite evidence in JSON without changing evaluator inputs."""
    if isinstance(value, float) and not math.isfinite(value):
        label = (
            "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
        )
        nonfinite.append({"path": path, "value": label})
        return label
    if isinstance(value, dict):
        return {
            key: _encode_artifact(item, path + "." + str(key), nonfinite)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [
            _encode_artifact(item, path + "[" + str(index) + "]", nonfinite)
            for index, item in enumerate(value)
        ]
    return value


def subject_evidence(response) -> tuple[dict | None, str | None]:
    """Re-check an Apollo subject's recorded boundary before any GPU work.

    Direct responses carry no tools and keep their existing evidence. Apollo
    responses must carry the workspace-only boundary derived from the loaded
    recipe and an answer equal to the frozen candidate file.
    """
    metadata = response.metadata or {}
    if metadata.get("transport") != "apollo.execution.v1":
        return None, None
    from alphadiana.harness.apollo.boundary import WORKSPACE_ONLY, workspace_only_errors

    boundary = metadata.get("solver_boundary")
    answer = response.raw_output if isinstance(response.raw_output, str) else ""
    subject = {
        "harness": "apollo",
        "boundary": None,
        "recipe_sha256": metadata.get("recipe_sha256"),
        "composed_sha256": (boundary or {}).get("composed_sha256")
        if isinstance(boundary, dict)
        else None,
        "candidate_sha256": metadata.get("candidate_sha256"),
        "solver_boundary": boundary,
    }
    if not isinstance(boundary, dict):
        return subject, "Apollo response carries no solver boundary"
    if metadata.get("mcp_tool_session") is not None:
        return subject, "Apollo used a host MCP tool session"
    runtime = next(iter((boundary.get("runtimes") or {}).values()), {})
    subject["solver_model"] = runtime.get("model")
    errors = workspace_only_errors(boundary, candidate_file="main.py")
    if errors:
        return subject, "Apollo solver boundary rejected: " + "; ".join(errors)
    if (
        metadata.get("candidate_sha256")
        != hashlib.sha256(answer.encode("utf-8")).hexdigest()
    ):
        return subject, "Apollo answer is not the recorded frozen main.py"
    subject["boundary"] = WORKSPACE_ONLY
    return subject, None


def make_solution(response, definition: str, language: str) -> dict:
    if response.finish_reason in {"length", "timeout"}:
        raise ValueError(
            "Generation did not finish normally; do not score truncated source"
        )
    choices = response.response_json.get("choices", [])
    if choices and not choices[0].get("message", {}).get("content"):
        raise ValueError("No final assistant content; reasoning is not a candidate")
    # Direct's normalized answer can fall back to reasoning when final content
    # contains no extractable answer. Only its full final message is a candidate.
    source = str(response.raw_output or "").strip()
    # Backticks inside Python comments or strings are source, not an outer fence.
    if source.startswith("```"):
        match = re.fullmatch(
            r"\s*```(?:python|triton)?\s*\n(.*?)\n```\s*", source, re.DOTALL
        )
        if not match:
            raise ValueError(
                "Expected one complete source file, without prose or multiple fences"
            )
        source = match.group(1)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(
            f"Invalid Python source: {exc.msg} at line {exc.lineno}"
        ) from exc
    if not any(
        isinstance(node, ast.FunctionDef) and node.name == "run" for node in tree.body
    ):
        raise ValueError("Candidate must export a top-level run function")
    return {
        "name": "diana_"
        + digest({"definition": definition, "language": language, "source": source}),
        "definition": definition,
        "author": "diana",
        "spec": {
            "language": language,
            "target_hardware": ["cuda"],
            "entry_point": "main.py::run",
            "dependencies": [],
            "destination_passing_style": False,
        },
        "sources": [{"path": "main.py", "content": source}],
    }


def summarize_traces(
    definition: str, workloads: list[dict], solution: str, traces: list[dict]
) -> dict:
    """Never turn absent, duplicate, foreign or ambiguous traces into passes."""
    expected = {t["workload"]["uuid"]: t["workload"] for t in workloads}
    by_id, errors = {}, []
    for trace in traces:
        uid = trace.get("workload", {}).get("uuid")
        if (
            trace.get("definition") != definition
            or trace.get("solution") != solution
            or uid not in expected
            or trace.get("workload") != expected.get(uid)
        ):
            errors.append("Foreign or mismatched official trace")
            continue
        by_id.setdefault(uid, []).append(trace)
    rows = []
    for uid in expected:
        matches = by_id.get(uid, [])
        row = {
            "uuid": uid,
            "status": "MISSING",
            "category": "infrastructure_or_adapter",
        }
        if len(matches) > 1:
            row["status"] = "DUPLICATE"
        elif len(matches) == 1:
            evaluation = matches[0].get("evaluation") or {}
            status = evaluation.get("status", "MISSING_EVALUATION")
            row["status"] = status
            if status in _INCORRECT:
                row["category"] = "candidate_incorrect"
            elif status == "PASSED":
                perf = evaluation.get("performance") or {}
                numbers = [
                    perf.get(k)
                    for k in ("latency_ms", "reference_latency_ms", "speedup_factor")
                ]
                if evaluation.get("correctness") is not None and all(
                    isinstance(n, (int, float))
                    and not isinstance(n, bool)
                    and math.isfinite(n)
                    and n > 0
                    for n in numbers
                ):
                    row.update(
                        category="passed",
                        **{
                            k: perf[k]
                            for k in (
                                "latency_ms",
                                "reference_latency_ms",
                                "speedup_factor",
                            )
                        },
                    )
                else:
                    row["status"] = "INVALID_PASS_METRICS"
            elif status in {"COMPILE_ERROR", "RUNTIME_ERROR", "TIMEOUT"}:
                # Upstream does not reliably distinguish candidate failures from
                # compiler/CUDA/runtime setup failures. Keep logs and abstain.
                row["category"] = "unclassified_execution_failure"
        rows.append(row)
    counts = {
        category: sum(r["category"] == category for r in rows)
        for category in (
            "passed",
            "candidate_incorrect",
            "infrastructure_or_adapter",
            "unclassified_execution_failure",
        )
    }
    scorable = (
        bool(rows)
        and not errors
        and counts["infrastructure_or_adapter"] == 0
        and counts["unclassified_execution_failure"] == 0
    )
    return {
        "workloads": rows,
        "expected_workloads": len(expected),
        "observed_traces": len(traces),
        "counts": counts,
        "trace_errors": errors,
        "scorable": scorable,
        "definition_passed": scorable and counts["passed"] == len(expected),
    }


@register_scorer("flashinfer_bench")
class FlashInferScorer(Scorer):
    name = "flashinfer_bench"
    requires_environment = True

    def __init__(self) -> None:
        # One shared scorer serves the Runner's concurrent Direct requests.
        # Hold this through runtime validation, evaluation and cleanup so GPU
        # timing never overlaps another task's official evaluation in this run.
        self._runtime_lock = threading.RLock()

    def setup(self, config: dict) -> None:
        if set(config) - {"allow_execution"}:
            raise ValueError(
                "FlashInfer scorer accepts only allow_execution; official criteria cannot be overridden"
            )
        self._allow_execution = config.get("allow_execution") is True
        self._runtime = None
        self._target_gpu = None

    def validate_task(self, task) -> None:
        with self._runtime_lock:
            self._validate_task(task)

    def _validate_task(self, task) -> None:
        if not getattr(self, "_allow_execution", False):
            raise RuntimeError(
                "Enable allow_execution only inside an isolated, approved GPU environment"
            )
        binding = task.metadata["flashinfer"]
        target = binding["inventory"]["target_gpu"]
        if self._runtime is None:
            from .runtime import OfficialRuntime

            self._runtime = OfficialRuntime(target)
            self._target_gpu = target
        if self._target_gpu != target:
            raise ValueError("Cannot mix FlashInfer target GPUs in one scorer")
        self._runtime.validate(binding["definition"], binding["workloads"])

    def score(self, task, response) -> ScoreResult:
        queued_at = time.monotonic()
        with self._runtime_lock:
            return self._score(
                task, response, scoring_queue_time_sec=time.monotonic() - queued_at
            )

    def _score(self, task, response, *, scoring_queue_time_sec: float) -> ScoreResult:
        self.validate_task(task)
        binding = task.metadata["flashinfer"]
        manifest = binding["inventory"]
        definition = binding["definition"]
        workloads = binding["workloads"]
        evidence = {
            "benchmark_revision": manifest["benchmark_revision"],
            "dataset_revision": manifest["dataset_revision"],
            "manifest_sha256": manifest["manifest_sha256"],
            "stage": binding["stage"],
            "selected_definitions": binding["selected_definitions"],
            "language": binding["language"],
            "prompt_version": binding["prompt_version"],
            "prompt_sha256": binding["prompt_sha256"],
            "generation_time_sec": response.wall_time_sec,
            "scoring_queue_time_sec": scoring_queue_time_sec,
            "compilation_time_sec": None,
            "evaluation_wall_time_sec": None,
        }
        self._save(response, "inventory.json", manifest)
        self._save(response, "definition.json", definition)
        self._save(response, "workloads.json", workloads)
        subject, boundary_error = subject_evidence(response)
        if subject is not None:
            evidence["subject"] = subject
        if boundary_error is not None:
            evidence.update(category="subject_boundary_unverified", scorable=False)
            self._save(response, "evaluation.json", evidence)
            return ScoreResult(
                None,
                None,
                "All official workloads pass",
                None,
                boundary_error,
                {
                    "error": "flashinfer_subject_boundary_unverified",
                    "flashinfer": evidence,
                },
            )
        solution = None
        try:
            solution = make_solution(response, task.task_id, binding["language"])
        except ValueError as exc:
            evidence.update(
                category="candidate_format_error",
                candidate_error=str(exc),
                expected_workloads=len(workloads),
                observed_traces=0,
            )
            self._save(response, "evaluation.json", evidence)
            return ScoreResult(
                False,
                0.0,
                "All official workloads pass",
                None,
                str(exc),
                {"flashinfer": evidence},
            )
        self._save(response, "solution.json", solution)
        self._save(response, "traces.json", [])
        response.workspace_file_contents["flashinfer/main.py"] = solution["sources"][0][
            "content"
        ]
        started = time.monotonic()
        try:
            result = self._runtime.evaluate(
                definition, workloads, solution, binding["dataset_root"]
            )
            traces = result.pop("traces")
            evidence.update(result)
            self._save(response, "traces.json", traces)
            summary = summarize_traces(
                task.task_id, workloads, solution["name"], traces
            )
            evidence.update(summary)
            evidence["category"] = (
                "scored" if summary["scorable"] else "incomplete_evaluation"
            )
        except Exception as exc:
            logger.exception(
                "FlashInfer official evaluation failed for %s", task.task_id
            )
            evidence.update(
                category="infrastructure_or_adapter",
                exception_type=type(exc).__name__,
                exception=str(exc),
                expected_workloads=len(workloads),
                scorable=False,
            )
        evidence["evaluation_wall_time_sec"] = time.monotonic() - started
        self._save(response, "evaluation.json", evidence)
        if not evidence["scorable"]:
            return ScoreResult(
                None,
                None,
                "All official workloads pass",
                solution["name"],
                "Official evaluation incomplete; inspect preserved evidence",
                {"error": "flashinfer_evaluation_incomplete", "flashinfer": evidence},
            )
        passed = evidence["definition_passed"]
        return ScoreResult(
            passed,
            float(passed),
            "All official workloads pass",
            solution["name"],
            "Official all-workload correctness",
            {"flashinfer": evidence},
        )

    @staticmethod
    def _save(response, name: str, value) -> None:
        path = f"flashinfer/{name}"
        nonfinite = []
        encoded = _encode_artifact(value, "$", nonfinite)
        response.workspace_file_contents[path] = json.dumps(
            encoded, indent=2, ensure_ascii=False, allow_nan=False
        )
        response.artifact_manifest.setdefault("files", {})[
            "flashinfer_" + name.removesuffix(".json")
        ] = path
        sidecar = path + ".nonfinite.json"
        sidecar_key = "flashinfer_" + name + ".nonfinite"
        if nonfinite:
            response.workspace_file_contents[sidecar] = json.dumps(
                {"encoding": "ieee754_nonfinite_strings_v1", "values": nonfinite},
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
            response.artifact_manifest["files"][sidecar_key] = sidecar
        else:
            response.workspace_file_contents.pop(sidecar, None)
            response.artifact_manifest["files"].pop(sidecar_key, None)

    def teardown(self) -> None:
        with self._runtime_lock:
            self._runtime = None
            self._target_gpu = None
