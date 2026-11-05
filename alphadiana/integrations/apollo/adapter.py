"""Optional Apollo subject adapter using its public single-problem execution API.

Only task ID and problem text cross into Apollo. This in-process adapter is a
public-input boundary, not a filesystem sandbox for protected holdout data.
"""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

import json
import threading
import time
from pathlib import Path
from uuid import uuid4

from alphacore.identity import component_identity, measure_package
from alphadiana.harness.registry import register_agent
from alphadiana.harness.base import Agent, AgentResponse


class ApolloExecutionError(RuntimeError):
    """A retained incomplete workflow must not become a valid scored attempt."""

    error_type = "agent_error"

    def __init__(self, response):
        super().__init__("Apollo workflow did not complete")
        self.partial_response = response


@register_agent("apollo")
class ApolloAgent(Agent):
    name = "apollo"
    version = "execution-api.v1"
    owns_task_runtime = True
    runtime_isolation_mode = "apollo_in_process_public_input"

    @classmethod
    def validate_experiment_config(cls, config):
        if config.strict_isolation:
            return [
                "Apollo in-process adapter does not provide strict filesystem isolation"
            ]
        return []

    def setup(self, config):
        if not isinstance(config, dict) or set(config) != {
            "config_path",
            "output_root",
        }:
            raise ValueError(
                "Apollo adapter requires exactly config_path and output_root"
            )
        for name in ("config_path", "output_root"):
            if (
                not isinstance(config[name], (str, Path))
                or not str(config[name]).strip()
            ):
                raise ValueError(f"Apollo adapter {name} must be a nonempty path")
        try:
            import alphaapollo
            from alphaapollo import execution
        except ImportError as error:
            raise RuntimeError(
                "Install the optional alphadiana[apollo] execution dependency"
            ) from error
        if execution.EXECUTION_API_VERSION != 1:
            raise ValueError("Apollo adapter requires execution API version 1")
        self._execution = execution
        self._config = execution.load_run_config(Path(config["config_path"]))
        self._output_root = Path(config["output_root"]).resolve()
        self._identity = {
            "apollo": measure_package(alphaapollo, "alphaapollo"),
            "core": component_identity(),
        }
        self._lock = threading.Lock()
        self._active = set()
        self._closed = False

    def solve(self, task, sandbox=None):
        if sandbox is not None:
            raise ValueError(
                "Apollo owns its runtime; a Diana sandbox cannot be silently ignored"
            )
        if task.attachments:
            raise ValueError(
                "Apollo execution API version 1 accepts text only; attachments are unsupported"
            )
        control = self._execution.RunControl()
        with self._lock:
            if self._closed:
                raise RuntimeError("Apollo adapter is closed")
            self._active.add(control)
        output = self._output_root / uuid4().hex
        started = time.monotonic()
        try:
            result = self._execution.execute_problem(
                self._config,
                task_id=task.task_id,
                problem=task.problem,
                output_dir=output,
                control=control,
            )
            records = _jsonl(result.trajectory_path)
            workflow = self._execution.workflow_result_record(result.workflow_result)
            response = self._response(records, workflow, output)
            response.answer = result.final_answer
            response.raw_output = result.final_answer or ""
            response.finish_reason = result.termination_reason or result.status
            response.wall_time_sec = result.wall_seconds
            response.token_usage = {
                key: value
                for key, value in (
                    ("prompt_tokens", result.prompt_tokens),
                    ("completion_tokens", result.completion_tokens),
                )
                if value is not None
            }
            if len(response.token_usage) == 2:
                response.token_usage["total_tokens"] = sum(
                    response.token_usage.values()
                )
            response.metadata.update(
                apollo_status=result.status,
                model_calls=result.model_calls,
                tool_calls=result.tool_calls,
            )
            if result.status != "completed":
                raise ApolloExecutionError(response)
            return response
        except Exception as error:
            if getattr(error, "partial_response", None) is None:
                response = self._response([], None, output)
                response.wall_time_sec = time.monotonic() - started
                response.finish_reason = type(error).__name__
                response.metadata["apollo_status"] = "failed"
                # Apollo owns checkpoint serialization. Preserve its bytes and
                # paths without pretending a failed workflow has a final result.
                try:
                    response.response_json["partial_artifacts"] = {
                        path.name: path.read_text(encoding="utf-8")
                        for path in output.glob("*.jsonl")
                    }
                except (OSError, UnicodeError) as capture_error:
                    response.metadata["partial_artifact_capture_error"] = str(
                        capture_error
                    )
                error.partial_response = response
            raise
        finally:
            with self._lock:
                self._active.discard(control)

    def _response(self, records, workflow, output):
        return AgentResponse(
            answer=None,
            trajectory=_trajectory(records),
            response_json={
                "schema_version": "alphadiana.apollo-response.v1",
                "workflow": workflow,
                "trajectories": records,
            },
            metadata={
                "transport": "apollo.execution.v1",
                "components": self._identity,
                "apollo_output_directory": str(output),
                "isolation_mode": self.runtime_isolation_mode,
            },
            artifact_manifest={"apollo_output_directory": str(output)},
        )

    def cancel(self):
        """Request cooperative stop; arbitrary provider calls have no hard deadline."""
        with self._lock:
            for control in self._active:
                control.cancel()

    def teardown(self):
        with self._lock:
            self._closed = True
            for control in self._active:
                control.cancel()


def _jsonl(path):
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not all(isinstance(record, dict) for record in records):
        raise ValueError("Apollo trajectory artifact must contain JSON objects")
    return records


def _trajectory(records):
    """Render turns for Diana while retaining all canonical records separately."""
    steps = []
    for record in records:
        for turn in record["turns"]:
            response = turn["generation_response"]
            steps.append(
                {
                    "role": "assistant",
                    "type": "message",
                    "content": response["content"],
                    "thinking": response.get("reasoning_content") or "",
                    "tool_calls": [
                        {
                            "id": call["id"],
                            "tool": call["function"]["name"],
                            "input": {"arguments": call["function"]["arguments"]},
                        }
                        for call in response.get("tool_calls", [])
                    ],
                }
            )
            transition = turn["environment_transition"]
            observation = transition["metadata"].get(
                "observation", transition["observation"]
            )
            if isinstance(observation, dict) and observation.get("call_id"):
                steps.append(
                    {
                        "role": "tool",
                        "type": "tool_result",
                        "tool_results": [
                            {
                                "tool_use_id": observation["call_id"],
                                "content": observation.get("content", ""),
                                "is_error": observation.get("kind")
                                in {"tool_error", "tool_refusal"},
                            }
                        ],
                    }
                )
    return steps


# Retain historical trusted pickle and reflection paths through the compatibility alias.
ApolloExecutionError.__module__ = "alphadiana.harness.apollo"
ApolloAgent.__module__ = "alphadiana.harness.apollo"
_jsonl.__module__ = "alphadiana.harness.apollo"
_trajectory.__module__ = "alphadiana.harness.apollo"

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness.apollo'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness'), 'apollo', _sys.modules[__name__])
