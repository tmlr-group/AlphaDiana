"""Optional manifest-bound Apollo robot execution and native evidence scoring.

The existing text adapter remains separate. Apollo owns robot execution and
evidence validation; Diana owns task selection and the final score. Neither a
planner's answer nor a cached scalar score can establish simulator success.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

from alphadiana.harness._native.process import run_native
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer

from .robotics_worker import check_episode


def expected_episode(task) -> dict:
    """Project only execution protocol inputs, excluding evaluator answers."""
    raw = task.metadata.get("robotics")
    if not isinstance(raw, dict) or raw.get("benchmark") != "liberopro":
        raise ValueError("apollo_robotics requires a LIBERO-Pro native task")
    required = {
        "benchmark",
        "suite",
        "task_index",
        "task_name",
        "seed",
        "episode_index",
        "horizon",
        "asset_sha256",
    }
    if not required.issubset(raw):
        raise ValueError("Incomplete native robot task protocol")
    expected = {
        key: raw[key]
        for key in (
            "benchmark",
            "suite",
            "task_index",
            "task_name",
            "seed",
            "episode_index",
            "horizon",
            "asset_sha256",
        )
    }
    expected["initial_state_start"] = raw.get("initial_state_start", 0)
    for key in ("task_index", "seed", "episode_index", "initial_state_start"):
        if type(expected[key]) is not int or expected[key] < 0:
            raise ValueError(f"Invalid native task {key}")
    if expected["initial_state_start"] + expected["episode_index"] >= 50:
        raise ValueError("Native task initial state is outside the published range")
    if type(expected["horizon"]) is not int or expected["horizon"] < 1:
        raise ValueError("Invalid native task horizon")
    for key in ("suite", "task_name"):
        if not isinstance(expected[key], str) or not expected[key]:
            raise ValueError(f"Invalid native task {key}")
    assets = expected["asset_sha256"]
    if not isinstance(assets, dict) or set(assets) != {"bddl", "init_states"}:
        raise ValueError("Native task requires its exact BDDL/initial-state assets")
    if any(
        not isinstance(v, str) or re.fullmatch(r"[0-9a-f]{64}", v) is None
        for v in assets.values()
    ):
        raise ValueError("Native task assets require SHA-256 digests")
    return expected


def verified_episode(task, root: Path):
    """Read the planned identity and complete native evidence through Apollo."""
    from alphaapollo.workflows.robotics import read_episode, read_robotics_episode_plan

    manifest, plan = read_robotics_episode_plan(root)
    if (
        manifest["method"].get("driver") != "agent"
        or manifest["backend"].get("type") == "fake"
    ):
        raise ValueError(
            "Apollo native evidence requires an agent and real robot backend"
        )
    if manifest["method"].get("memory") is not None:
        raise ValueError("Apollo native evidence must be task-isolated without memory")
    if len(plan["entries"]) != 1:
        raise ValueError("Apollo execution must contain exactly one robot episode")
    entry = plan["entries"][0]
    check_episode(expected_episode(task), entry["episode"])
    readback = read_episode(
        root,
        entry,
        manifest_digest=plan["run_manifest_digest"],
        evaluator_identity=manifest["evaluator"]["identity"],
    )
    if readback.rejection is not None:
        raise ValueError(f"Apollo native evidence rejected: {readback.rejection}")
    projection = readback.projection
    if (
        projection is None
        or projection.validity != "VALID"
        or projection.error
        or type(projection.correct) is not bool
    ):
        raise ValueError("Apollo episode did not produce a valid native outcome")
    return readback, plan["run_manifest_digest"]


def validate_config(config: dict) -> None:
    try:
        importlib.import_module("psutil")
    except ImportError as exc:
        raise ValueError("apollo_robotics requires alphadiana[native-process]") from exc
    if not isinstance(config, dict) or set(config) != {
        "python_executable",
        "config_paths",
        "timeout",
    }:
        raise ValueError(
            "apollo_robotics requires python_executable, config_paths and timeout"
        )
    executable = config["python_executable"]
    if (
        not isinstance(executable, str)
        or not Path(executable).is_absolute()
        or not Path(executable).is_file()
        or not os.access(executable, os.X_OK)
    ):
        raise ValueError("python_executable must be an absolute installed interpreter")
    timeout = config["timeout"]
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive finite episode deadline")
    paths = config["config_paths"]
    if not isinstance(paths, dict) or not paths:
        raise ValueError("config_paths must map Diana task IDs to Apollo recipe paths")
    for key, path in paths.items():
        if (
            not isinstance(key, str)
            or not key
            or not isinstance(path, str)
            or not Path(path).is_absolute()
            or not Path(path).is_file()
        ):
            raise ValueError(
                "config_paths requires task IDs and existing absolute recipe paths"
            )


class ApolloRoboticsExecutionError(RuntimeError):
    """Preserve partial sidecars without turning a stopped worker into a score."""

    error_type = "agent_error"

    def __init__(
        self, message: str, response: AgentResponse, *, error_type="agent_error"
    ):
        super().__init__(message)
        self.partial_response = response
        self.error_type = error_type


@register_agent("apollo_robotics")
class ApolloRoboticsAgent(Agent):
    name = "apollo_robotics"
    version = "robotics-api.v1"
    owns_task_runtime = True
    runtime_isolation_mode = "apollo_owned_process"

    @classmethod
    def validate_experiment_config(cls, config):
        errors = []
        if config.benchmark_name != "liberopro":
            errors.append("apollo_robotics currently supports liberopro only")
        if config.scorer_name != "apollo_robotics_episode":
            errors.append("apollo_robotics requires scorer 'apollo_robotics_episode'")
        if config.strict_isolation:
            errors.append(
                "apollo_robotics process ownership is not a filesystem sandbox"
            )
        for name, expected in (
            ("num_samples", 1),
            ("max_concurrent", 1),
            ("task_retries", 0),
            ("redo_all", True),
        ):
            if getattr(config, name) != expected:
                errors.append(f"apollo_robotics requires {name}={expected}")
        try:
            validate_config(config.agent_config)
        except (TypeError, ValueError, OSError) as exc:
            errors.append(str(exc))
        return errors

    def setup(self, config):
        validate_config(config)
        self.config = {**config, "config_paths": dict(config["config_paths"])}

    def solve(self, task, sandbox=None):
        if sandbox is not None or task.attachments:
            raise ValueError("apollo_robotics accepts no extra sandbox or attachments")
        expected = expected_episode(task)
        if task.metadata.get("sample_index", 0) != 0:
            raise ValueError("apollo_robotics runs exactly one sample per native task")
        path = self.config["config_paths"].get(task.task_id)
        if path is None:
            raise ValueError("No frozen Apollo configuration for this Diana task")
        lifecycle = task.metadata.get("_lifecycle_path")
        execution_id = task.metadata.get("execution_id")
        if (
            not lifecycle
            or not isinstance(execution_id, str)
            or not execution_id.isalnum()
        ):
            raise ValueError("Run apollo_robotics through Diana Runner")
        artifact_root = Path(lifecycle).resolve().parent.parent / "artifacts"
        directory = artifact_root / "apollo_robotics" / execution_id
        directory.mkdir(parents=True, mode=0o700)
        root = directory / "execution"
        request = {
            "config_path": path,
            "config_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "expected": expected,
            "output_root": str(root),
        }
        request_path = directory / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        response = AgentResponse(
            answer=None,
            metadata={
                "execution_mode": self.name,
                "apollo_execution_id": execution_id,
                "artifact_root": str(artifact_root),
            },
        )
        environment = dict(os.environ)
        environment["ALPHADIANA_PROCESS_INVOCATION"] = uuid.uuid4().hex
        response.metadata["process_invocation"] = environment[
            "ALPHADIANA_PROCESS_INVOCATION"
        ]
        started = time.monotonic()
        try:
            run_native(
                [
                    self.config["python_executable"],
                    "-I",
                    str(Path(__file__).with_name("robotics_worker.py")),
                    "--request",
                    str(request_path),
                ],
                cwd=directory,
                env=environment,
                log=directory / "worker.log",
                timeout=self.config["timeout"],
            )
            readback, digest = verified_episode(task, root)
            response.answer = readback.projection.correct
            response.finish_reason = readback.projection.terminal_reason
            response.response_json = {
                "run_manifest_digest": digest,
                "episode_id": readback.projection.episode_id,
            }
            if readback.record.metrics_evidence_status == "complete":
                response.token_usage = {
                    "prompt_tokens": readback.record.prompt_tokens,
                    "completion_tokens": readback.record.completion_tokens,
                }
            return response
        except Exception as exc:
            response.finish_reason = type(exc).__name__
            error_type = (
                "timeout"
                if isinstance(exc, subprocess.TimeoutExpired)
                else "agent_error"
            )
            raise ApolloRoboticsExecutionError(
                str(exc), response, error_type=error_type
            ) from exc
        finally:
            response.wall_time_sec = time.monotonic() - started
            try:
                response.artifact_manifest = {
                    "files": {
                        "apollo_" + p.relative_to(directory).as_posix(): p.relative_to(
                            artifact_root
                        ).as_posix()
                        for p in directory.rglob("*")
                        if p.is_file() and not p.is_symlink()
                    }
                }
            except OSError as exc:
                response.metadata["artifact_capture_error"] = str(exc)


@register_scorer("apollo_robotics_episode")
class ApolloRoboticsScorer(Scorer):
    name = "apollo_robotics_episode"

    def validate_task(self, task):
        expected_episode(task)

    @staticmethod
    def _score(task, response, root):
        readback, digest = verified_episode(task, root)
        projection = readback.projection
        if (
            type(response.answer) is not bool
            or response.answer != projection.correct
            or response.response_json.get("run_manifest_digest") != digest
            or response.response_json.get("episode_id") != projection.episode_id
        ):
            raise ValueError("Apollo response differs from verified native evidence")
        return ScoreResult(
            correct=projection.correct,
            score=float(projection.correct),
            expected=True,
            predicted=projection.correct,
            rationale="Verified Apollo native robot episode",
            metadata={
                "native_success": projection.correct,
                "policy_steps": projection.policy_steps,
                "run_manifest_digest": digest,
            },
        )

    def score(self, task, response):
        reference = response.artifact_manifest.get("files", {}).get(
            "apollo_execution/episode_plan.json"
        )
        if not isinstance(reference, str):
            raise ValueError("Missing Apollo native episode plan")
        base = Path(response.metadata["artifact_root"]).resolve()
        path = (base / reference).resolve()
        if Path(reference).is_absolute() or not path.is_relative_to(base):
            raise ValueError("Apollo evidence reference escapes the artifact directory")
        return self._score(task, response, path.parent)

    def rescore(self, task, response, *, artifacts):
        matches = [
            r
            for r in artifacts.records()
            if r["task_id"] == task.task_id
            and r.get("metadata", {}).get("apollo_execution_id")
            == response.metadata.get("apollo_execution_id")
        ]
        if len(matches) != 1:
            raise ValueError("Cannot identify the saved Apollo execution")
        path = artifacts.file(matches[0], "apollo_execution/episode_plan.json")
        if path is None:
            raise ValueError("Missing saved Apollo episode plan")
        return self._score(task, response, path.parent)
