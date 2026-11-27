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
import signal
import subprocess
import threading
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from alphadiana.harness._native.process import run_native
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.native_episode import OFFICIAL_EXCLUSION_REASON
from alphadiana.scorer.registry import register_scorer

from .robodojo_layouts import OfficialLayoutStreams
from .robotics_gate import MIN_AGENT_DEADLINE_S
from .robotics_slots import (
    SlotPool,
    SlotsCancelled,
    parse_gpu_slots,
    rdsim_slot_hooks,
    slot_policy,
)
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


class EpisodeIdentityError(ValueError):
    """Evidence belongs to another case, driver or backend: a protocol error."""


class OfficialExclusionEvidence(ValueError):
    """A verified official RoboDojo exclusion, not a VALID scored outcome."""

    def __init__(self, readback, digest: str, native: dict):
        super().__init__("Official RoboDojo support-arm instability exclusion")
        self.readback, self.digest, self.native = readback, digest, native


def _official_exclusion(readback) -> dict | None:
    """The native outcome when it is a complete official instability exclusion."""
    evidence = getattr(readback, "evidence", None) or {}
    native = (
        ((evidence.get("execution") or {}).get("boundaries") or {}).get("robodojo")
        or {}
    ).get("native_outcome")
    projection = readback.projection
    if (
        isinstance(native, dict)
        and native.get("status") == OFFICIAL_EXCLUSION_REASON
        and native.get("native_unstable") is True
        and native.get("complete") is True
        and native.get("valid_for_success_rate") is False
        and native.get("metric_authority") == "vla-evaluation-harness"
        and getattr(projection, "terminal_reason", None) == OFFICIAL_EXCLUSION_REASON
    ):
        return native
    return None


def verified_episode(task, root: Path, *, driver: str = "agent", on_official_reset=None):
    """Read the planned identity and complete native evidence through Apollo.

    Raises ``EpisodeIdentityError`` when the evidence is for another case,
    driver or backend, and ``OfficialExclusionEvidence`` for a verified
    official exclusion; any other failure means no valid native outcome.
    """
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
        raise EpisodeIdentityError(
            "Apollo native evidence requires the selected driver and real robot backend"
        )
    if manifest["method"].get("memory") is not None:
        raise EpisodeIdentityError(
            "Apollo native evidence must be task-isolated without memory"
        )
    if len(plan["entries"]) != 1:
        raise EpisodeIdentityError(
            "Apollo execution must contain exactly one robot episode"
        )
    entry = plan["entries"][0]
    try:
        check_episode(expected, entry["episode"], driver)
    except ValueError as exc:
        raise EpisodeIdentityError(str(exc)) from exc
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
    native = _official_exclusion(readback)
    if native is not None:
        raise OfficialExclusionEvidence(readback, plan["run_manifest_digest"], native)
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


# Diana's process deadline is only a backstop: Apollo's own 6000 s agent
# episode clock decides budget exhaustion, and Diana adds startup/teardown room.
DEFAULT_TIMEOUT_S = {"agent": MIN_AGENT_DEADLINE_S, "direct": 3600}
# Planner-free drivers (direct, replay) need no planner start-up room.
DEFAULT_PLANNER_FREE_TIMEOUT_S = 3600
# rd-sim tears its container down for up to ~20 s after SIGTERM; give the
# worker this long before its process group is killed.
TERMINATE_GRACE_S = 30
_REQUIRED_OPTIONS = {"python_executable", "config_paths"}
_OPTIONAL_OPTIONS = {"timeout", "gpu_slots", "reportable", "rd_setup_result", "attempt"}
_ATTEMPT_ROLES = {"primary", "replacement"}


def _validate_attempt(value) -> dict:
    """A replacement attempt is a separate labelled run, never a silent redo."""
    if value is None:
        return {"role": "primary"}
    if not isinstance(value, dict) or value.get("role") not in _ATTEMPT_ROLES:
        raise ValueError("attempt.role must be 'primary' or 'replacement'")
    if value["role"] == "primary":
        if set(value) != {"role"}:
            raise ValueError("A primary attempt takes no other attempt fields")
        return {"role": "primary"}
    if set(value) != {"role", "replaces_run_id", "reason"} or not all(
        isinstance(value[key], str) and value[key]
        for key in ("replaces_run_id", "reason")
    ):
        raise ValueError("A replacement attempt requires replaces_run_id and reason")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value["replaces_run_id"]):
        raise ValueError("attempt.replaces_run_id must be a Diana run ID")
    return dict(value)


def validate_config(config: dict, *, allow_unbounded: bool = False) -> None:
    try:
        importlib.import_module("psutil")
    except ImportError as exc:
        raise ValueError("apollo_robotics requires alphadiana[native-process]") from exc
    if (
        not isinstance(config, dict)
        or not _REQUIRED_OPTIONS <= set(config)
        or not set(config) <= _REQUIRED_OPTIONS | _OPTIONAL_OPTIONS
    ):
        raise ValueError(
            "apollo_robotics requires python_executable and config_paths; optional "
            f"{sorted(_OPTIONAL_OPTIONS)}"
        )
    if "gpu_slots" in config:
        parse_gpu_slots(config["gpu_slots"])
    if type(config.get("reportable", False)) is not bool:
        raise ValueError("reportable must be a boolean")
    if "rd_setup_result" in config and (
        not isinstance(config["rd_setup_result"], str)
        or not Path(config["rd_setup_result"]).is_absolute()
    ):
        raise ValueError("rd_setup_result must be an absolute path")
    _validate_attempt(config.get("attempt"))
    executable = config["python_executable"]
    if (
        not isinstance(executable, str)
        or not Path(executable).is_absolute()
        or not Path(executable).is_file()
        or not os.access(executable, os.X_OK)
    ):
        raise ValueError("python_executable must be an absolute installed interpreter")
    timeout = config.get("timeout", DEFAULT_TIMEOUT_S["agent"])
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


def _infra_reason(exc: BaseException, phase: str, terminating: bool = False) -> str:
    """Name why no verified native outcome exists, for infra-invalid reporting."""
    if terminating or isinstance(exc, SlotsCancelled):
        return "runner_terminated"  # Diana itself received SIGTERM/SIGINT
    named = getattr(exc, "infra_reason", None)
    if isinstance(named, str) and named:
        return named  # e.g. an outside agent failed while Apollo served the episode
    if isinstance(exc, subprocess.TimeoutExpired):
        return "diana_timeout"  # Diana killed the worker at its backstop deadline
    if phase == "evidence":
        return "evidence_invalid"  # the worker exited, but evidence is not VALID
    return "worker_failed"


class _Worker:
    """One in-flight episode worker and the rd-sim launcher it started.

    The worker runs in its own session, so neither a terminal signal nor a
    signal to Diana's process group reaches it. Termination is explicit:
    SIGTERM to the worker group and to its ``rdsim_launch`` processes (which
    forward it to rd-sim and wait for the container teardown), a grace
    period, then ``run_native`` kills whatever remains.
    """

    def __init__(self, invocation: str, port: int | None):
        self.invocation, self.port = invocation, port
        self.process = None

    def _launchers(self) -> list:
        import psutil

        found = []
        for process in psutil.process_iter():
            try:
                if process.uids().real != os.getuid():
                    continue
                command = process.cmdline()
                if not any("rdsim_launch" in part for part in command):
                    continue
                marked = (
                    process.environ().get("ALPHADIANA_PROCESS_INVOCATION")
                    == self.invocation
                )
                on_port = self.port is not None and any(
                    a == "--port" and b == str(self.port)
                    for a, b in zip(command, command[1:])
                )
                if marked or on_port:
                    found.append(process)
            except (psutil.Error, OSError):
                continue
        return found

    def signal(self) -> list:
        """Send SIGTERM to the worker group and its launchers; do not wait."""
        launchers = self._launchers()
        if self.process is not None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for launcher in launchers:
            try:
                launcher.terminate()
            except Exception:
                pass
        return launchers

    def terminate(self, process, grace: float = None) -> None:
        """``run_native``'s termination step: SIGTERM, then wait the grace."""
        self.process = process
        launchers = self.signal()
        deadline = time.monotonic() + (TERMINATE_GRACE_S if grace is None else grace)
        while time.monotonic() < deadline:
            if process.poll() is not None and not any(
                launcher.is_running() for launcher in launchers
            ):
                return
            time.sleep(0.5)


def _evidence_at_kill(task, root: Path, driver: str) -> dict:
    try:
        readback, _ = verified_episode(task, root, driver=driver)
    except Exception as exc:  # no or unusable evidence is the expected case
        return {"valid": False, "reason": f"{type(exc).__name__}: {exc}"[:500]}
    return {"valid": True, "native_success": readback.projection.correct}


class ApolloRoboticsProtocolError(ValueError):
    """The run itself is wrong (case, recipe or configuration): stop the run."""

    error_type = "protocol_error"

    def __init__(self, message: str, response: AgentResponse):
        super().__init__(message)
        self.partial_response = response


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
        # One sample per case, no in-run retry and no in-place redo: a
        # replacement attempt must be a new, labelled run (see ``attempt``).
        for name, expected in (
            ("num_samples", 1),
            ("task_retries", 0),
            ("redo_all", True),
        ):
            if getattr(config, name) != expected:
                errors.append(f"apollo_robotics requires {name}={expected}")
        options = config.agent_config if isinstance(config.agent_config, dict) else {}
        slots = options.get("gpu_slots")
        if slots is None:
            if config.max_concurrent != 1:
                errors.append(
                    "apollo_robotics requires max_concurrent=1 unless gpu_slots "
                    "assigns each concurrent episode its own GPU slot"
                )
        else:
            if config.benchmark_name != "robodojo":
                errors.append("apollo_robotics gpu_slots apply only to RoboDojo")
            try:
                count = len(parse_gpu_slots(slots)[0])
            except ValueError:
                count = None  # validate_config reports the detail below
            if count is not None and not 1 <= config.max_concurrent <= count:
                errors.append(
                    f"apollo_robotics max_concurrent must be between 1 and the "
                    f"{count} configured GPU slots"
                )
        if options.get("reportable") is True and config.benchmark_name != "robodojo":
            errors.append("apollo_robotics reportable runs are RoboDojo-only")
        attempt = options.get("attempt")
        if (
            isinstance(attempt, dict)
            and attempt.get("replaces_run_id") is not None
            and attempt.get("replaces_run_id") == getattr(config, "run_id", None)
        ):
            errors.append("A replacement run must use a new run_id")
        try:
            validate_config(config.agent_config, allow_unbounded=True)
        except (TypeError, ValueError, OSError) as exc:
            errors.append(str(exc))
        return errors

    def setup(self, config, *, recipe_env=None):
        validate_config(config, allow_unbounded=True)
        self._recipe_env = dict(recipe_env or {})
        self.config = {
            **config,
            "config_paths": dict(config["config_paths"]),
            "timeout": config.get(
                "timeout",
                DEFAULT_TIMEOUT_S.get(self.driver, DEFAULT_PLANNER_FREE_TIMEOUT_S),
            ),
        }
        self._official_layouts = OfficialLayoutStreams()
        self.attempt = _validate_attempt(config.get("attempt"))
        self.slots = None
        self.slot_policy = None
        if "gpu_slots" in config:
            probe, reclaim = rdsim_slot_hooks(os.environ)
            self.slot_policy = slot_policy(config["gpu_slots"])
            self.slots = SlotPool(
                *parse_gpu_slots(config["gpu_slots"]),
                ledger_dir=config["gpu_slots"].get("ledger_dir"),
                probe=probe,
                reclaim=reclaim,
                max_starting=self.slot_policy["host_max_starting"],
                host_starting_s=self.slot_policy["host_starting_s"],
            )
        self.halted = None
        self.terminating = False
        self._inflight: dict[str, _Worker] = {}
        self._inflight_lock = threading.Lock()
        self.provenance = None
        if config.get("reportable") is True:
            from .robotics_gate import reportable_provenance

            # Refuse before any episode starts; the result is attached to
            # every record of this run.
            self.provenance = reportable_provenance(
                self.config,
                driver=self.driver,
                concurrent=self.slots is not None and len(self.slots) > 1,
                recipe_env=self._recipe_env,
            )
            self.provenance = {**self.provenance, "slot_policy": self.slot_policy}

    # The Runner traps SIGTERM/SIGINT while this agent dispatches (see
    # alphadiana.workflows.termination): it stops new work, calls
    # begin_termination, records every in-flight episode and exits within
    # termination_bound_s.
    terminates_on_signal = True
    termination_bound_s = TERMINATE_GRACE_S + 30

    def begin_termination(self) -> None:
        """Start no new episode and SIGTERM every in-flight worker; never block.

        Each worker thread then runs its normal path: the grace period, the
        kill, an infra-invalid ``runner_terminated`` record and the slot
        release, without waiting out a slot quarantine.
        """
        self.terminating = True
        if self.slots is not None:
            self.slots.cancel()
        with self._inflight_lock:
            workers = list(self._inflight.values())
        for worker in workers:
            worker.signal()

    def _protocol_error(self, message: str, response: AgentResponse):
        """Stop the run: every later episode is refused without starting."""
        with self._inflight_lock:
            if self.halted is None:
                self.halted = message
                if self.slots is not None:
                    self.slots.cancel()
        response.answer = None
        response.metadata["robotics_outcome"] = "protocol_error"
        return ApolloRoboticsProtocolError(message, response)

    def _read_worker_result(self, task, root, request, response):
        if "layout_cursor" not in request:
            return verified_episode(task, root, driver=self.driver)

        def record_reset(evidence):
            cursor = request["layout_cursor"]
            try:
                selected = self._official_layouts.advance(request["expected"], cursor, evidence)
            except ValueError as exc:
                raise EpisodeIdentityError(str(exc)) from exc
            response.metadata["robodojo_layout"] = {
                "cursor": cursor,
                "selected": selected,
            }

        return verified_episode(task, root, driver=self.driver, on_official_reset=record_reset)

    def solve(self, task, sandbox=None):
        # Every record, even one refused before execution, carries its
        # attempt label and outcome.
        response = AgentResponse(
            answer=None,
            metadata={
                "execution_mode": self.name,
                "robotics_attempt": dict(self.attempt),
            },
        )
        if self.provenance is not None:
            response.metadata["robotics_provenance"] = self.provenance
        try:
            if self.halted is not None:
                raise ValueError(f"Run halted after a protocol error: {self.halted}")
            if sandbox is not None or task.attachments:
                raise ValueError(
                    "apollo_robotics accepts no extra sandbox or attachments"
                )
            expected = expected_episode(task)
            if task.metadata.get("sample_index", 0) != 0:
                raise ValueError(
                    "apollo_robotics runs exactly one sample per native task"
                )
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
            config_sha256 = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            if self.provenance is not None and (
                self.provenance["recipes"].get(path, {}).get("sha256") != config_sha256
            ):
                raise ValueError(f"Recipe {path} changed after the reporting gate")
            layout_cursor = None
            if expected.get("protocol") == OFFICIAL_LOOP_PROTOCOL:
                layout_cursor = self._official_layouts.begin(expected)
        except ValueError as exc:
            raise self._protocol_error(str(exc), response) from exc
        artifact_root = Path(lifecycle).resolve().parent.parent / "artifacts"
        directory = artifact_root / "apollo_robotics" / execution_id
        directory.mkdir(parents=True, mode=0o700)
        root = directory / "execution"
        request = {
            "config_path": path,
            "config_sha256": config_sha256,
            "expected": expected,
            "output_root": str(root),
        }
        if self.provenance is not None:
            request["composed_sha256"] = self.provenance["recipes"][path]["composed_sha256"]
        if layout_cursor is not None:
            request["layout_cursor"] = layout_cursor
        if self.driver != "agent":
            request["driver"] = self.driver
        response.metadata.update(
            apollo_execution_id=execution_id, artifact_root=str(artifact_root)
        )
        environment = {**os.environ, **self._recipe_env}
        environment["ALPHADIANA_PROCESS_INVOCATION"] = uuid.uuid4().hex
        response.metadata["process_invocation"] = environment[
            "ALPHADIANA_PROCESS_INVOCATION"
        ]
        slot = None
        phase = "worker"
        started = time.monotonic()
        invocation = environment["ALPHADIANA_PROCESS_INVOCATION"]
        try:
            if self.terminating:
                raise SlotsCancelled("The run is terminating; no new episode starts")
            if self.slot_policy is not None:
                response.metadata["robotics_slot_policy"] = self.slot_policy
            if self.slots is not None:
                # Waiting for a slot or a same-GPU start gap happens before the
                # episode's deadline starts; only the worker run is timed.
                slot = self.slots.acquire()
                request["slot"] = slot.to_dict()
                request["concurrent"] = len(self.slots) > 1
                environment["ROBODOJO_GPU"] = str(slot.gpu)
                response.metadata["robotics_slot"] = slot.to_dict()
                started = time.monotonic()
            request_path = directory / "request.json"
            request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
            worker = _Worker(invocation, None if slot is None else slot.worker_port)

            if self.halted is not None:
                raise EpisodeIdentityError(
                    f"Run halted after a protocol error: {self.halted}"
                )

            def started_worker(process):
                worker.process = process
                with self._inflight_lock:
                    self._inflight[invocation] = worker
                if self.halted is not None:
                    worker.signal()
                    raise EpisodeIdentityError(f"Run halted after a protocol error: {self.halted}")
                if self.terminating:  # the signal arrived while it started
                    worker.signal()

            self._run_worker(
                [
                    self.config["python_executable"],
                    "-I",
                    str(Path(__file__).with_name("robotics_worker.py")),
                    "--request",
                    str(request_path),
                ],
                directory=directory,
                environment=environment,
                response=response,
                on_start=started_worker,
                on_terminate=worker.terminate,
            )
            phase = "evidence"
            try:
                readback, digest = self._read_worker_result(task, root, request, response)
            except OfficialExclusionEvidence as exclusion:
                # The official evaluator drops support-arm instability from its
                # denominator: unscored, and neither a failure nor infra-invalid.
                response.metadata["robotics_outcome"] = "official_exclusion"
                response.finish_reason = OFFICIAL_EXCLUSION_REASON
                response.response_json = {
                    "run_manifest_digest": exclusion.digest,
                    "episode_id": exclusion.readback.projection.episode_id,
                    "native_outcome": exclusion.native,
                }
                return response
            response.metadata["robotics_outcome"] = "valid"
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
            refused = directory / "protocol_error.json"
            if isinstance(exc, SlotsCancelled) and self.halted is not None:
                raise self._protocol_error(f"Run halted after a protocol error: {self.halted}", response) from exc
            if isinstance(exc, EpisodeIdentityError) or refused.is_file():
                # The worker or its evidence is bound to another case or
                # recipe: a protocol error, never an infra-invalid episode.
                raise self._protocol_error(str(exc), response) from exc
            # No verified native outcome exists, so this episode is
            # infrastructure-invalid: unscored and outside every success rate.
            response.answer = None
            response.metadata["robotics_outcome"] = "infra_invalid"
            response.metadata["infra_reason"] = _infra_reason(
                exc, phase, self.terminating
            )
            if isinstance(exc, subprocess.TimeoutExpired):
                # Audit only: whether the killed episode had already left a
                # VALID native verdict (a too-tight deadline would hide it).
                response.metadata["evidence_at_kill"] = _evidence_at_kill(
                    task, root, self.driver
                )
            if response.metadata["infra_reason"] == "runner_terminated":
                error_type = "runtime_error"  # the run stopped, not the agent
            elif isinstance(exc, subprocess.TimeoutExpired):
                error_type = "timeout"
            else:
                error_type = "agent_error"
            raise ApolloRoboticsExecutionError(
                str(exc), response, error_type=error_type
            ) from exc
        finally:
            if slot is not None and not self.slots.release(slot):
                response.metadata["slot_quarantined"] = slot.to_dict()
            with self._inflight_lock:
                self._inflight.pop(invocation, None)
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


    def _run_worker(
        self, argv, *, directory, environment, response, on_start=None, on_terminate=None
    ):
        """Run Apollo's one-episode worker; subclasses may drive it alongside.

        ``on_start`` registers the worker for runner signals and ``on_terminate``
        replaces the deadline's SIGTERM-and-grace step, so an override must pass
        both through to ``run_native`` unchanged.
        """
        run_native(
            argv,
            cwd=directory,
            env=environment,
            log=directory / "worker.log",
            timeout=self.config["timeout"],
            terminate_grace_s=TERMINATE_GRACE_S,
            on_start=on_start,
            on_terminate=on_terminate,
        )


def unscored_score(response) -> ScoreResult:
    """Unscored result for an episode without a verified native outcome."""
    if response.metadata.get("robotics_outcome") == "protocol_error":
        return ScoreResult(
            correct=None,
            score=None,
            expected=True,
            predicted=None,
            rationale=(
                "Protocol error: the episode was refused or bound to another case "
                "or recipe; unscored. Its error is kept."
            ),
            metadata={"protocol_error": True},
        )
    return ScoreResult(
        correct=None,
        score=None,
        expected=True,
        predicted=None,
        rationale=(
            "Infrastructure-invalid robot episode: no verified native outcome; "
            "unscored and outside the success rate. Its runtime error is kept."
        ),
        metadata={
            "infra_invalid": True,
            "infra_reason": response.metadata.get("infra_reason"),
        },
    )


def robotics_attempts(records) -> dict:
    """Split primary records from labelled replacements without double counting.

    Records may come from several runs. Each task sample has at most one
    primary record; a replacement must name the run it replaces and a primary
    record of the same task sample. Primary numbers use primary records only.
    """
    primary, replacements = {}, []
    for record in records:
        metadata = record.get("metadata") or {}
        attempt = metadata.get("robotics_attempt") or {"role": "primary"}
        key = (record["task_id"], record.get("sample_index", 0))
        if attempt.get("role") == "replacement":
            if not attempt.get("replaces_run_id"):
                raise ValueError("A replacement record must name the run it replaces")
            replacements.append(record)
        elif key in primary:
            raise ValueError(f"Two primary records for task sample {key}")
        else:
            primary[key] = record
    for record in replacements:
        key = (record["task_id"], record.get("sample_index", 0))
        if key not in primary:
            raise ValueError(f"Replacement for {key} has no primary record")
        source = primary[key].get("run_id")
        if not source:
            raise ValueError(
                f"Supply the source run_id on the legacy primary record for {key}"
            )
        if record["metadata"]["robotics_attempt"]["replaces_run_id"] != source:
            raise ValueError(f"Replacement for {key} names a different primary run")
    return {"primary": list(primary.values()), "replacements": replacements}


ROBOTICS_OUTCOMES = ("valid", "infra_invalid", "protocol_error", "official_exclusion")


def _outcome(record) -> str:
    outcome = (record.get("metadata") or {}).get("robotics_outcome")
    if outcome == "valid" and type(record.get("correct")) is not bool:
        return "unscored"  # a VALID episode whose scoring failed
    return outcome if outcome in ROBOTICS_OUTCOMES else "unlabelled"


def _process_means(records) -> dict:
    """Average each metric over episodes that recorded it."""
    blocks = [
        block
        for record in records
        if isinstance(
            block := (record.get("score_metadata") or {}).get("process_metrics"), dict
        )
        and "error" not in block
    ]
    values = defaultdict(list)
    count_maps = {"tool_calls_by_tool": Counter(), "tool_calls_by_disposition": Counter()}
    count_map_episodes = Counter()
    stop_reasons = Counter()
    for block in blocks:
        for name, value in block.items():
            if name in count_maps and isinstance(value, dict):
                count_map_episodes[name] += 1
                count_maps[name].update(
                    {key: count for key, count in value.items() if type(count) is int and count >= 0}
                )
            elif type(value) is int or (type(value) is float and math.isfinite(value)):
                values[name].append(value)
        reason = block.get("stop_reason")
        if isinstance(reason, str):
            stop_reasons[reason] += 1
    means = {name: sum(items) / len(items) for name, items in values.items()}
    for name, counts in count_maps.items():
        # Missing keys within a recorded map represent zero calls.
        for key, total in counts.items():
            means[f"{name}.{key}"] = total / count_map_episodes[name]
    return {
        "episodes": len(blocks),
        "means": dict(sorted(means.items())),
        "stop_reasons": dict(stop_reasons),
    }


def _tally(records) -> dict:
    counts = {name: 0 for name in (*ROBOTICS_OUTCOMES, "unscored", "unlabelled")}
    for record in records:
        counts[_outcome(record)] += 1
    valid = [record for record in records if _outcome(record) == "valid"]
    successes = sum(record.get("correct") is True for record in valid)
    graded = [
        record["score"]
        for record in valid
        if (record.get("score_metadata") or {}).get("score_source") == "native_graded"
    ]
    return {
        "episodes": len(records),
        "successes": successes,
        "success_rate": successes / counts["valid"] if counts["valid"] else None,
        # Official tiered score (0-1) over valid episodes that recorded one;
        # the rest are excluded from the mean and counted apart.
        "mean_graded_score": sum(graded) / len(graded) if graded else None,
        "graded_scored": len(graded),
        "graded_missing": len(valid) - len(graded),
        "process_metrics": _process_means(valid),
        **counts,
    }


def _task_name(record) -> str:
    robotics = (record.get("task_metadata") or {}).get("robotics") or {}
    name = (robotics.get("case") or {}).get("task") or robotics.get("task_name")
    return name if isinstance(name, str) else record["task_id"]


def robotics_summary(records) -> dict:
    """Success over valid primary episodes; every other outcome counted apart.

    Diana's planned-sample views (avg@k, pass@k, expected-sample accuracy)
    count an unscored episode as a failure; robotics reports use this summary,
    where infra-invalid, protocol-error and excluded episodes leave the
    denominator and replacements are reported beside, never inside, it.
    ``per_task`` repeats the primary tally for each native task.
    """
    split = robotics_attempts(records)
    tasks = {}
    for record in split["primary"]:
        tasks.setdefault(_task_name(record), []).append(record)
    return {
        "primary": _tally(split["primary"]),
        "replacements": _tally(split["replacements"]),
        "per_task": {name: _tally(group) for name, group in sorted(tasks.items())},
    }


@register_scorer("apollo_robotics_episode")
class ApolloRoboticsScorer(Scorer):
    name = "apollo_robotics_episode"
    driver = "agent"

    def validate_task(self, task):
        expected_episode(task)

    @classmethod
    def _score_exclusion(cls, task, response, root):
        try:
            verified_episode(task, root, driver=cls.driver)
        except OfficialExclusionEvidence as exclusion:
            if (
                response.answer is not None
                or response.response_json.get("run_manifest_digest") != exclusion.digest
                or response.response_json.get("episode_id")
                != exclusion.readback.projection.episode_id
            ):
                raise ValueError(
                    "Apollo response differs from the verified exclusion"
                ) from exclusion
            return ScoreResult(
                correct=None,
                score=None,
                expected=True,
                predicted=None,
                rationale=(
                    "Official RoboDojo support-arm instability exclusion: unscored "
                    "and outside the success-rate denominator."
                ),
                metadata={
                    "native_official_exclusion": True,
                    "native_success": exclusion.native.get("native_success"),
                    "native_score": exclusion.native.get("score"),
                    "run_manifest_digest": exclusion.digest,
                },
            )
        raise ValueError("A claimed exclusion has a VALID scored native outcome")

    @classmethod
    def _score(cls, task, response, root):
        if response.finish_reason == OFFICIAL_EXCLUSION_REASON:
            return cls._score_exclusion(task, response, root)
        readback, digest = verified_episode(task, root, driver=cls.driver)
        projection = readback.projection
        if (
            type(response.answer) is not bool
            or response.answer != projection.correct
            or response.response_json.get("run_manifest_digest") != digest
            or response.response_json.get("episode_id") != projection.episode_id
        ):
            raise ValueError("Apollo response differs from verified native evidence")
        evidence = getattr(readback, "evidence", None) or {}
        robodojo = (
            ((evidence.get("execution") or {}).get("boundaries") or {}).get("robodojo")
            or {}
        )
        native = robodojo.get("native_outcome") or {}
        graded = native.get("native_score")
        if not (type(graded) in (int, float) and 0 <= graded <= 1):
            graded = None
        return ScoreResult(
            correct=projection.correct,
            # The official tiered score when the worker recorded one, else success.
            score=float(projection.correct) if graded is None else float(graded),
            expected=True,
            predicted=projection.correct,
            rationale="Verified Apollo native robot episode",
            metadata={
                "native_success": projection.correct,
                "policy_steps": projection.policy_steps,
                "run_manifest_digest": digest,
                "score_source": "success_fallback" if graded is None else "native_graded",
                "native_score": graded,
                **{
                    name: native.get(name)
                    for name in (
                        "native_score_raw",
                        "score_tiers_completed",
                        "score_tiers",
                        "native_score_error",
                    )
                },
                "process_metrics": robodojo.get("process_metrics"),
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
        if response.answer is None and response.finish_reason != (
            OFFICIAL_EXCLUSION_REASON
        ):
            # The record keeps its error; rescoring never turns an episode
            # without verified evidence into a measured failure.
            return unscored_score(response)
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
