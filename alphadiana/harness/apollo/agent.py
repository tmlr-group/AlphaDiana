"""Optional Apollo subject adapter using its public single-problem execution API.

Only task ID and problem text cross into Apollo. This in-process adapter is a
public-input boundary, not a filesystem sandbox for protected holdout data.
"""

from __future__ import annotations


import copy
import hashlib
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
        # Lifecycle state exists before any validation can fail, so cancel()
        # and teardown() stay safe after a failed setup.
        self._lock = threading.Lock()
        self._active = set()
        self._sessions = set()
        self._closed = False
        if (
            not isinstance(config, dict)
            or not {"config_path", "output_root"} <= set(config)
            or set(config) - {"config_path", "output_root", "tool_session", "timeout"}
        ):
            raise ValueError(
                "Apollo adapter requires config_path and output_root, "
                "plus optional tool_session and timeout"
            )
        config = copy.deepcopy(config)
        self._timeout = config.get("timeout", DEFAULT_TOOL_SESSION_TIMEOUT_S)
        if (
            isinstance(self._timeout, bool)
            or not isinstance(self._timeout, (int, float))
            or not 0 < self._timeout < float("inf")
        ):
            raise ValueError(
                "Apollo adapter timeout must be a positive number of seconds"
            )
        self._tool_session = config.get("tool_session")
        if self._tool_session is not None:
            from alphadiana.harness.pi.tool_session import validate_tool_session

            validate_tool_session(self._tool_session)
            if self._tool_session.get("native_tools") or self._tool_session.get(
                "allow_candidate_extensions"
            ):
                raise ValueError(
                    "Apollo tool sessions expose only the provider's granted MCP tools"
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
        if self._tool_session is not None and not hasattr(
            execution, "tool_environment_binding"
        ):
            raise RuntimeError(
                "Apollo tool sessions require an Apollo build whose execute_problem "
                "accepts environment_binding (alphaapollo.execution.tool_environment_binding)"
            )
        from alphadiana.results.apollo_boundary import claims_workspace_only, describe

        self._execution = execution
        self._config, self._settings_identity = self._load_configuration(config)
        self._recipe_sha256 = self._settings_identity["recipe_sha256"]
        self._boundary = describe(self._config)
        # Only a run that qualifies for the workspace-only label is held to it;
        # other Apollo runs record the description without being aborted by it.
        self._enforce_boundary = claims_workspace_only(self._boundary)
        self._output_root = Path(config["output_root"]).resolve()
        self._identity = {
            "apollo": measure_package(alphaapollo, "alphaapollo"),
            "core": component_identity(),
        }

    @staticmethod
    def configuration_identity(config, *, run_config=None):
        """Settings that change Apollo's scored behavior, without credentials.

        Binds the solver recipe bytes, Apollo's digest of the composed and
        environment-resolved recipe (Hydra defaults and ``${oc.env:...}`` values
        such as the model; Apollo leaves out credentials and endpoint URLs), the
        model endpoints (normalized base URLs without user info, query or
        fragment), the timeout and the operator tool session (credential-bearing
        bindings redacted as for Pi), so a changed recipe, model, endpoint or tool
        service cannot reuse saved scores under the same run ID. ``run_config``
        is the already composed recipe; otherwise it is composed here.
        """
        return ApolloAgent._load_configuration(config, run_config=run_config)[1]

    @staticmethod
    def _load_configuration(config, *, run_config=None):
        import hashlib

        from alphaapollo.execution import load_run_config
        from alphaapollo.workflows.config import config_digest

        from alphadiana.harness.pi.agent import PiAgent

        path = Path(config["config_path"])
        recipe = path.read_bytes()
        loaded = load_run_config(path) if run_config is None else run_config
        if path.read_bytes() != recipe:
            raise ValueError("Apollo recipe changed while loading configuration")
        tool_session = config.get("tool_session")
        return loaded, {
            "schema": "alphadiana.apollo-settings.v3",
            "recipe_sha256": hashlib.sha256(recipe).hexdigest(),
            "resolved_recipe_digest": config_digest(loaded),
            "model_endpoints": _model_endpoints(loaded),
            "timeout": config.get("timeout", DEFAULT_TOOL_SESSION_TIMEOUT_S),
            "tool_session": None
            if tool_session is None
            else PiAgent.configuration_identity({"tool_session": tool_session}),
        }

    def execution_identity(self):
        return copy.deepcopy(self._settings_identity)

    def validate_resume(self, manifest, *, has_results):
        if has_results and (self._tool_session or {}).get("files"):
            raise ValueError(
                "Apollo tool-session file bindings use mutable references; saved "
                "results cannot be reused safely. Use a new run_id."
            )

    def solve(self, task, sandbox=None):
        if sandbox is not None:
            raise ValueError(
                "Apollo owns its runtime; a Diana sandbox cannot be silently ignored"
            )
        grants = task.metadata.get("mcp_tool_grants")
        if grants is not None or self._tool_session is not None:
            if grants is None or self._tool_session is None:
                raise ValueError(
                    "task MCP grants and the operator tool_session must be supplied together"
                )
            return self._solve_with_tool_session(task, grants)
        return self._solve(task)

    def _solve_with_tool_session(self, task, grants):
        """Run Apollo against Diana's task-owned MCP session and keep its receipt.

        The provider process, call admission, budget, replay checks and receipt
        are Diana's, exactly as for Pi; Apollo only sees forwarding tools whose
        definitions were registered against the provider catalog.
        """
        from dataclasses import asdict

        from alphadiana.harness._native.evidence import redact_payload
        from alphadiana.harness.pi.tool_session import TaskToolSession

        session = TaskToolSession(
            self._tool_session,
            task_id=task.task_id,
            tool_ids=grants,
            local=True,
            remaining_timeout=self._timeout,
            endpoint=False,
        )
        control = self._execution.RunControl()
        with self._lock:
            if self._closed:
                raise RuntimeError("Apollo adapter is closed")
            self._active.add(control)
            self._sessions.add(session)
        try:
            with session:
                specs = _session_tool_specs(session.catalog())
                session.register_client(
                    list(session.tool_ids),
                    [_spec_descriptor(spec) for spec in specs],
                    client=self.version,
                )
                binding = self._execution.tool_environment_binding(
                    _SessionToolExecutor(session),
                    tool_specs=specs,
                    identity=APOLLO_TOOL_SESSION_IDENTITY,
                    max_tool_calls=self._tool_session.get("max_calls", 50),
                    # The session already bounds each result; show it in full
                    # rather than Apollo's default 1 KiB stream excerpt.
                    max_observation_stream_bytes=min(
                        self._tool_session.get("max_result_bytes", 1048576),
                        MAX_OBSERVATION_STREAM_BYTES,
                    ),
                )
                response = self._solve(
                    task, environment_binding=binding, control=control
                )
            session.raise_if_failed(require_ready=True)
        except Exception as exc:
            partial = getattr(exc, "partial_response", None) or AgentResponse(
                answer=None
            )
            partial.metadata["mcp_tool_session"] = session.receipt()
            exc.partial_response = AgentResponse(
                **redact_payload(asdict(partial), credentials=session.credentials)
            )
            raise
        finally:
            with self._lock:
                self._sessions.discard(session)
                self._active.discard(control)
        response.metadata["mcp_tool_session"] = session.receipt()
        return AgentResponse(
            **redact_payload(asdict(response), credentials=session.credentials)
        )

    def _solve(self, task, environment_binding=None, control=None):
        from alphadiana.results.apollo_boundary import assert_unchanged
        from .public_assets import bind_public_images

        if self._enforce_boundary:
            assert_unchanged(self._boundary, self._config)
        control = control if control is not None else self._execution.RunControl()
        with self._lock:
            if self._closed:
                raise RuntimeError("Apollo adapter is closed")
            self._active.add(control)
        output = self._output_root / uuid4().hex
        started = time.monotonic()
        try:
            control.check()
            config, problem, workspace_binding, public_images = bind_public_images(
                self._execution, self._config, task, output
            )
            result = self._execution.execute_problem(
                config,
                task_id=task.task_id,
                problem=problem,
                output_dir=output,
                control=control,
                **(
                    {"workspace_binding": workspace_binding}
                    if workspace_binding is not None
                    else {}
                ),
                **(
                    {"environment_binding": environment_binding}
                    if environment_binding is not None
                    else {}
                ),
            )
            if self._enforce_boundary:
                # The host could change while the agent ran; re-check after it.
                assert_unchanged(self._boundary, self._config)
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
                public_images=public_images,
                recipe_sha256=self._recipe_sha256,
                solver_boundary=self._boundary,
                candidate_sha256=_candidate_sha256(result),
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
        if not hasattr(self, "_lock"):
            return
        with self._lock:
            for control in self._active:
                control.cancel()
            sessions = tuple(self._sessions)
        for session in sessions:
            session.cancel()

    def teardown(self):
        # The runner may tear down an agent whose setup never ran.
        if not hasattr(self, "_lock"):
            return
        with self._lock:
            self._closed = True
            for control in self._active:
                control.cancel()
            sessions = tuple(self._sessions)
        for session in sessions:
            session.cancel()


# Preserve the qualified names used by old callers and existing pickles.
ApolloAgent.__module__ = "alphadiana.integrations.apollo.adapter"
ApolloExecutionError.__module__ = "alphadiana.integrations.apollo.adapter"


# Like Pi's per-task deadline, bounding provider startup and every tool call.
DEFAULT_TOOL_SESSION_TIMEOUT_S = 1800

# A provided-environment recipe must declare exactly this identity; it attributes
# the recipe's tools to Diana's task-owned MCP session.
APOLLO_TOOL_SESSION_IDENTITY = {"provider": "alphadiana.mcp_tool_session", "version": 1}
# Apollo's largest accepted per-stream observation (2 MiB).
MAX_OBSERVATION_STREAM_BYTES = 2 * 1024 * 1024


def _model_endpoints(run_config):
    """Normalized backend base URLs per runtime; Apollo's digest omits them."""
    from collections.abc import Mapping
    from urllib.parse import urlsplit, urlunsplit

    endpoints = {}
    for name, runtime in sorted(run_config.runtimes.items()):
        options = runtime.options if isinstance(runtime.options, Mapping) else {}
        backend = options.get("backend")
        backend_options = backend.get("options") if isinstance(backend, Mapping) else None
        base_url = (
            backend_options.get("base_url") if isinstance(backend_options, Mapping) else None
        )
        if not isinstance(base_url, str) or not base_url.strip():
            continue
        parts = urlsplit(base_url.strip())
        host = (parts.hostname or "").lower()
        if ":" in host:
            host = f"[{host}]"
        try:
            port = parts.port
        except ValueError as error:
            raise ValueError(f"runtime {name!r} has an invalid base_url port") from error
        netloc = host if port is None else f"{host}:{port}"
        endpoints[name] = urlunsplit(
            (parts.scheme.lower(), netloc, parts.path.rstrip("/"), "", "")
        )
    return endpoints


def _session_tool_specs(catalog):
    from alphacore.execution.tools.base import ToolSpec

    return tuple(
        ToolSpec(entry["name"], entry["description"], entry["inputSchema"])
        for entry in catalog
    )


def _spec_descriptor(spec):
    from alphacore.execution.tools.base import _thaw_json

    return {
        "name": spec.tool_id,
        "description": spec.description,
        "inputSchema": _thaw_json(spec.parameters),
    }


class _SessionToolExecutor:
    """Forward each Apollo tool request through the task's admitted MCP session."""

    def __init__(self, session):
        self._session = session

    def execute(self, request, context):
        from alphacore.execution.tools.base import ToolResponse, _thaw_json

        reply = self._session.call(
            request.call_id, request.tool_id, _thaw_json(request.arguments)
        )
        if reply["error"] is not None:
            return ToolResponse(
                call_id=request.call_id,
                tool_id=request.tool_id,
                stderr=json.dumps({"error": {"code": reply["error"]}}),
                exit_code=2,
            )
        result = reply["result"]
        text = "\n".join(
            block["text"] if block.get("type") == "text" else json.dumps(block)
            for block in result.get("content", ())
        )
        failed = result.get("isError", False)
        return ToolResponse(
            call_id=request.call_id,
            tool_id=request.tool_id,
            stdout="" if failed else text,
            stderr=text if failed else "",
            exit_code=1 if failed else 0,
        )


def _candidate_sha256(result):
    """Digest of a frozen candidate file, checked against the returned answer."""
    output = getattr(getattr(result, "workflow_result", None), "output", None)
    artifact = (getattr(output, "metadata", None) or {}).get("candidate_artifact")
    if not isinstance(artifact, dict) or result.final_answer is None:
        return None
    digest = hashlib.sha256(result.final_answer.encode("utf-8")).hexdigest()
    if artifact.get("sha256") != digest:
        raise ValueError("Apollo answer differs from its frozen candidate file")
    return digest


def _jsonl(path):
    with path.open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream if line.strip()]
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
