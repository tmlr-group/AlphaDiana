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

from .robodojo_layouts import OfficialLayoutStreams
from .robotics_worker import (
    APOLLO_DRIVERS,
    FAST_PROTOCOL,
    OFFICIAL_LOOP_PROTOCOL,
    check_episode,
    check_robodojo_reset,
)


def _expected_robocasa_episode(raw: dict) -> dict:
    from alphadiana.benchmarks.robotics.benchmark import robocasa_catalog

    if "source_revision" in raw and not isinstance(raw["source_revision"], str):
        raise ValueError("Invalid RoboCasa source_revision")
    revision, catalog = robocasa_catalog(raw.get("source_revision"))
    matches = [row for row in catalog if row["task_name"] == raw.get("task_name")]
    if len(matches) != 1 or matches[0]["suite"] != raw.get("suite"):
        raise ValueError("RoboCasa task differs from its prepared catalog")
    row = matches[0]
    for key in ("seed", "episode_index", "horizon"):
        if type(raw.get(key)) is not int or raw[key] < 0:
            raise ValueError(f"Invalid native task {key}")
    if raw["seed"] >= 2**32:
        raise ValueError("Invalid native task seed")
    count = raw.get("episode_count", 1)
    if raw["episode_index"] != 0 or type(count) is not int or count != 1:
        raise ValueError("Apollo RoboCasa evaluation requires one fresh rollout 0")
    start = raw.get("initial_state_start", 0)
    if type(start) is not int or start != 0:
        raise ValueError("RoboCasa has no selectable LIBERO initial_state_start")
    if "task_index" in raw and (
        type(raw["task_index"]) is not int or raw["task_index"] != row["task_index"]
    ):
        raise ValueError("RoboCasa task_index differs from its prepared catalog")
    extra = raw.get("extra_episode_steps", 0)
    if type(extra) is not int or extra < 0 or raw["horizon"] != row["horizon"] + extra:
        raise ValueError(
            "RoboCasa horizon differs from its native catalog plus extra steps"
        )
    if raw.get("split") not in ("pretrain", "target"):
        raise ValueError("Invalid RoboCasa scene split")
    from alphacore.environments.robotics.sources import VERSIONS

    return {
        "benchmark": "robocasa",
        "suite": row["suite"],
        "task_index": row["task_index"],
        "task_name": row["task_name"],
        "seed": raw["seed"],
        "episode_index": 0,
        "horizon": raw["horizon"],
        "extra_episode_steps": extra,
        "split": raw["split"],
        "source_revision": revision,
        "robosuite_revision": VERSIONS["robosuite"],
    }


def expected_episode(task) -> dict:
    """Project only execution protocol inputs, excluding evaluator answers."""
    raw = task.metadata.get("robotics")
    if isinstance(raw, dict) and raw.get("benchmark") == "robodojo":
        from alphadiana.benchmarks.robotics.robodojo import expected_robodojo_episode

        return expected_robodojo_episode(raw)
    if isinstance(raw, dict) and raw.get("benchmark") == "robocasa":
        return _expected_robocasa_episode(raw)
    if not isinstance(raw, dict) or raw.get("benchmark") != "liberopro":
        raise ValueError(
            "apollo_robotics requires a LIBERO-Pro or RoboCasa native task"
        )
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


def verified_episode(task, root: Path, *, driver: str = "agent", on_official_reset=None):
    """Read the planned identity and complete native evidence through Apollo."""
    from alphaapollo.workflows.robotics import read_episode, read_robotics_episode_plan

    manifest, plan = read_robotics_episode_plan(root)
    expected = expected_episode(task)
    if (
        driver not in APOLLO_DRIVERS
        or manifest["method"].get("driver") != driver
        or manifest["backend"].get("type")
        != {"liberopro": "libero", "robocasa": "robocasa", "robodojo": "robodojo"}[
            expected["benchmark"]
        ]
    ):
        raise ValueError(
            "Apollo native evidence requires the selected driver and real robot backend"
        )
    if manifest["method"].get("memory") is not None:
        raise ValueError("Apollo native evidence must be task-isolated without memory")
    if len(plan["entries"]) != 1:
        raise ValueError("Apollo execution must contain exactly one robot episode")
    entry = plan["entries"][0]
    check_episode(expected, entry["episode"], driver)
    readback = read_episode(
        root,
        entry,
        manifest_digest=plan["run_manifest_digest"],
        evaluator_identity=manifest["evaluator"]["identity"],
    )
    if readback.rejection is not None:
        raise ValueError(f"Apollo native evidence rejected: {readback.rejection}")
    if on_official_reset is not None:
        # An official exclusion still consumes the scene selected by its reset.
        on_official_reset(readback.evidence)
    projection = readback.projection
    if (
        projection is None
        or projection.validity != "VALID"
        or projection.error
        or type(projection.correct) is not bool
    ):
        raise ValueError("Apollo episode did not produce a valid native outcome")
    if expected.get("protocol") == FAST_PROTOCOL:
        check_robodojo_reset(expected, readback.evidence)
    return readback, plan["run_manifest_digest"]


def validate_config(config: dict, *, allow_unbounded: bool = False) -> None:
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
    if not (allow_unbounded and timeout is None) and (
        type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0
    ):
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
    driver = "agent"
    paired_scorer = "apollo_robotics_episode"
    benchmarks = {"liberopro", "robocasa", "robodojo"}

    @classmethod
    def validate_experiment_config(cls, config):
        errors = []
        if config.benchmark_name not in cls.benchmarks:
            errors.append(f"{cls.name} supports {', '.join(sorted(cls.benchmarks))}")
        if config.benchmark_name == "robocasa":
            episodes = config.benchmark_config.get("episodes", 1)
            if type(episodes) is not int or episodes != 1:
                errors.append(
                    "apollo_robotics requires one fresh RoboCasa episode per task"
                )
        if config.scorer_name != cls.paired_scorer:
            errors.append(f"{cls.name} requires scorer '{cls.paired_scorer}'")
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
            validate_config(config.agent_config, allow_unbounded=True)
        except (TypeError, ValueError, OSError) as exc:
            errors.append(str(exc))
        return errors

    def setup(self, config):
        validate_config(config, allow_unbounded=True)
        self.config = {**config, "config_paths": dict(config["config_paths"])}
        self._official_layouts = OfficialLayoutStreams()

    def _read_worker_result(self, task, root, request, response):
        if "layout_cursor" not in request:
            return verified_episode(task, root, driver=self.driver)

        def record_reset(evidence):
            cursor = request["layout_cursor"]
            selected = self._official_layouts.advance(
                request["expected"], cursor, evidence
            )
            response.metadata["robodojo_layout"] = {
                "cursor": cursor,
                "selected": selected,
            }

        return verified_episode(task, root, driver=self.driver, on_official_reset=record_reset)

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
        if expected.get("protocol") == OFFICIAL_LOOP_PROTOCOL:
            request["layout_cursor"] = self._official_layouts.begin(expected)
        if self.driver != "agent":
            request["driver"] = self.driver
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
            readback, digest = self._read_worker_result(task, root, request, response)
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
    driver = "agent"

    def validate_task(self, task):
        expected_episode(task)

    @classmethod
    def _score(cls, task, response, root):
        readback, digest = verified_episode(task, root, driver=cls.driver)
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


@register_agent("apollo_direct_vla")
class ApolloDirectVLAAgent(ApolloRoboticsAgent):
    """Planner-free RoboDojo execution through Apollo's public Direct workflow."""

    name = "apollo_direct_vla"
    driver = "direct"
    paired_scorer = "apollo_direct_vla_episode"
    benchmarks = {"robodojo"}


@register_scorer("apollo_direct_vla_episode")
class ApolloDirectVLAScorer(ApolloRoboticsScorer):
    name = "apollo_direct_vla_episode"
    driver = "direct"


@register_agent("apollo_robotics_replay")
class ApolloRoboticsReplayAgent(ApolloRoboticsAgent):
    """Model-free replay of one recorded RoboDojo trace, for path-equivalence checks.

    Diagnostic only: it shows this entry leaves scene, steps and verdict unchanged,
    and its score is not a method result.
    """

    name = "apollo_robotics_replay"
    driver = "replay"
    paired_scorer = "apollo_robotics_replay_episode"
    benchmarks = {"robodojo"}


@register_scorer("apollo_robotics_replay_episode")
class ApolloRoboticsReplayScorer(ApolloRoboticsScorer):
    name = "apollo_robotics_replay_episode"
    driver = "replay"
