"""Apollo robotics episode orchestration and registered driver agents."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path

from alphadiana.harness._native.process import run_native
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent
from alphadiana.scorer.native_episode import OFFICIAL_EXCLUSION_REASON

from ..robodojo_layouts import OfficialLayoutStreams
from ..robotics_slots import (
    SlotPool,
    SlotsCancelled,
    parse_gpu_slots,
    rdsim_slot_hooks,
    slot_policy,
)
from ..robotics_worker import OFFICIAL_LOOP_PROTOCOL
from . import facade_attr
from .config import (
    DEFAULT_PLANNER_FREE_TIMEOUT_S,
    DEFAULT_TIMEOUT_S,
    TERMINATE_GRACE_S,
    _validate_attempt,
    validate_config,
    validate_experiment_config,
)
from .evidence import (
    EpisodeIdentityError,
    OfficialExclusionEvidence,
    expected_episode,
    verified_episode,
)
from .worker import (
    ApolloRoboticsProtocolError,
    _Worker,
    capture_artifacts,
    infra_execution_error,
)

_WORKER_SCRIPT = Path(__file__).parent.parent / "robotics_worker.py"
_ORIG_EXPECTED_EPISODE = expected_episode
_ORIG_RUN_NATIVE = run_native
_ORIG_SLOT_POOL = SlotPool
_ORIG_VERIFIED_EPISODE = verified_episode
_ORIG_WORKER = _Worker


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
        return validate_experiment_config(cls, config)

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
            pool_cls = facade_attr("SlotPool", SlotPool, _ORIG_SLOT_POOL)
            self.slots = pool_cls(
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
            from ..robotics_gate import reportable_provenance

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
        verify = facade_attr(
            "verified_episode", verified_episode, _ORIG_VERIFIED_EPISODE
        )
        if "layout_cursor" not in request:
            return verify(task, root, driver=self.driver)

        def record_reset(evidence):
            cursor = request["layout_cursor"]
            try:
                selected = self._official_layouts.advance(
                    request["expected"], cursor, evidence
                )
            except ValueError as exc:
                raise EpisodeIdentityError(str(exc)) from exc
            response.metadata["robodojo_layout"] = {
                "cursor": cursor,
                "selected": selected,
            }

        return verify(task, root, driver=self.driver, on_official_reset=record_reset)

    def _admit_task(self, task, sandbox):
        if self.halted is not None:
            raise ValueError(f"Run halted after a protocol error: {self.halted}")
        if sandbox is not None or task.attachments:
            raise ValueError("apollo_robotics accepts no extra sandbox or attachments")
        resolve_expected = facade_attr(
            "expected_episode", expected_episode, _ORIG_EXPECTED_EPISODE
        )
        expected = resolve_expected(task)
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
        config_sha256 = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if self.provenance is not None and (
            self.provenance["recipes"].get(path, {}).get("sha256") != config_sha256
        ):
            raise ValueError(f"Recipe {path} changed after the reporting gate")
        layout_cursor = None
        if expected.get("protocol") == OFFICIAL_LOOP_PROTOCOL:
            layout_cursor = self._official_layouts.begin(expected)
        return path, config_sha256, expected, lifecycle, execution_id, layout_cursor

    def _record_exclusion(self, response: AgentResponse, exclusion) -> AgentResponse:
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

    def _record_valid(self, response: AgentResponse, readback, digest) -> AgentResponse:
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

    def _prepare_episode_request(self, admitted, response: AgentResponse):
        path, config_sha256, expected, lifecycle, execution_id, layout_cursor = admitted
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
            request["composed_sha256"] = self.provenance["recipes"][path][
                "composed_sha256"
            ]
        if layout_cursor is not None:
            request["layout_cursor"] = layout_cursor
        if self.driver != "agent":
            request["driver"] = self.driver
        invocation = uuid.uuid4().hex
        environment = {
            **os.environ,
            **self._recipe_env,
            "ALPHADIANA_PROCESS_INVOCATION": invocation,
        }
        response.metadata.update(
            apollo_execution_id=execution_id,
            artifact_root=str(artifact_root),
            process_invocation=invocation,
        )
        return artifact_root, directory, root, request, environment, invocation

    def _classify_episode_error(self, exc, task, directory, root, phase, response):
        response.finish_reason = type(exc).__name__
        refused = directory / "protocol_error.json"
        if isinstance(exc, SlotsCancelled) and self.halted is not None:
            return self._protocol_error(
                f"Run halted after a protocol error: {self.halted}", response
            )
        if isinstance(exc, EpisodeIdentityError) or refused.is_file():
            # The worker or its evidence is bound to another case or
            # recipe: a protocol error, never an infra-invalid episode.
            return self._protocol_error(str(exc), response)
        return infra_execution_error(
            exc,
            task=task,
            root=root,
            phase=phase,
            driver=self.driver,
            terminating=self.terminating,
            response=response,
        )

    def _dispatch_worker(
        self, directory, request, environment, invocation, slot, response
    ) -> None:
        request_path = directory / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        worker_cls = facade_attr("_Worker", _Worker, _ORIG_WORKER)
        worker = worker_cls(invocation, None if slot is None else slot.worker_port)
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
                raise EpisodeIdentityError(
                    f"Run halted after a protocol error: {self.halted}"
                )
            if self.terminating:  # the signal arrived while it started
                worker.signal()

        self._run_worker(
            [
                self.config["python_executable"],
                "-I",
                str(_WORKER_SCRIPT),
                "--request",
                str(request_path),
            ],
            directory=directory,
            environment=environment,
            response=response,
            on_start=started_worker,
            on_terminate=worker.terminate,
        )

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
            admitted = self._admit_task(task, sandbox)
        except ValueError as exc:
            raise self._protocol_error(str(exc), response) from exc
        artifact_root, directory, root, request, environment, invocation = (
            self._prepare_episode_request(admitted, response)
        )
        slot = None
        phase = "worker"
        started = time.monotonic()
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
            self._dispatch_worker(
                directory, request, environment, invocation, slot, response
            )
            phase = "evidence"
            try:
                readback, digest = self._read_worker_result(
                    task, root, request, response
                )
            except OfficialExclusionEvidence as exclusion:
                return self._record_exclusion(response, exclusion)
            return self._record_valid(response, readback, digest)
        except Exception as exc:
            raise self._classify_episode_error(
                exc, task, directory, root, phase, response
            ) from exc
        finally:
            if slot is not None and not self.slots.release(slot):
                response.metadata["slot_quarantined"] = slot.to_dict()
            with self._inflight_lock:
                self._inflight.pop(invocation, None)
            response.wall_time_sec = time.monotonic() - started
            capture_artifacts(directory, artifact_root, response)

    def _run_worker(
        self,
        argv,
        *,
        directory,
        environment,
        response,
        on_start=None,
        on_terminate=None,
    ):
        """Run Apollo's one-episode worker; subclasses may drive it alongside.

        ``on_start`` registers the worker for runner signals and ``on_terminate``
        replaces the deadline's SIGTERM-and-grace step, so an override must pass
        both through to ``run_native`` unchanged.
        """
        runner = facade_attr("run_native", run_native, _ORIG_RUN_NATIVE)
        runner(
            argv,
            cwd=directory,
            env=environment,
            log=directory / "worker.log",
            timeout=self.config["timeout"],
            terminate_grace_s=TERMINATE_GRACE_S,
            on_start=on_start,
            on_terminate=on_terminate,
        )


@register_agent("apollo_direct_vla")
class ApolloDirectVLAAgent(ApolloRoboticsAgent):
    """Planner-free RoboDojo execution through Apollo's public Direct workflow."""

    name = "apollo_direct_vla"
    driver = "direct"
    paired_scorer = "apollo_direct_vla_episode"
    benchmarks = {"robodojo"}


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
