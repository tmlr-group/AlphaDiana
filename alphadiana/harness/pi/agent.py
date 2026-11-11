"""Pi JSON CLI in a disposable Podman task container."""

from alphadiana.harness._native.invocation import NativePodmanAgent
from alphadiana.harness.registry import AgentRegistry


class PiAgent(NativePodmanAgent):
    supports_training_capture = True
    name = "pi"

    def solve(self, task, sandbox=None):
        if "tool_session" not in self.config:
            return super().solve(task, sandbox)
        if sandbox is not None:
            raise ValueError(
                "Pi owns its task runtime; an additional sandbox is unsupported"
            )
        from dataclasses import asdict
        import time

        from alphadiana.harness._native.evidence import redact_payload
        from alphadiana.harness.base import AgentResponse
        from alphadiana.harness.pi.tool_session import TaskToolSession

        started = time.monotonic()
        session = TaskToolSession(
            self.config["tool_session"],
            task_id=task.task_id,
            tool_ids=task.metadata.get("mcp_tool_grants"),
            local=self.config.get("runtime") == "process",
            remaining_timeout=self.config.get("timeout", 120),
        )
        try:
            with session:
                response = self._solve(task, tool_session=session, started=started)
            session.raise_if_failed(require_ready=True)
        except Exception as exc:
            # Preserve the original native error class while attaching the final
            # session receipt after the endpoint and provider have closed.
            partial = getattr(exc, "partial_response", AgentResponse(answer=None))
            partial.metadata["mcp_tool_session"] = session.receipt()
            exc.partial_response = AgentResponse(
                **redact_payload(
                    asdict(partial),
                    credentials=session.credentials + (self.config.get("api_key"),),
                )
            )
            raise
        response.metadata["mcp_tool_session"] = session.receipt()
        response.wall_time_sec = time.monotonic() - started
        return AgentResponse(
            **redact_payload(
                asdict(response),
                credentials=session.credentials + (self.config.get("api_key"),),
            )
        )


AgentRegistry.register("pi", PiAgent)
