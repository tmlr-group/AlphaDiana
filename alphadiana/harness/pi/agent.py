"""Pi JSON CLI in a disposable Podman task container."""

from alphadiana.harness._native.invocation import NativePodmanAgent
from alphadiana.harness.registry import AgentRegistry


class PiAgent(NativePodmanAgent):
    supports_training_capture = True
    name = "pi"

    @staticmethod
    def configuration_identity(config, *, environment_credentials=False):
        """Bind model/tool settings with the selected credential policy."""
        import hashlib
        import json

        from alphadiana.harness._native.evidence import redact_payload
        from alphadiana.results.store import (
            _looks_sensitive_key,
            _redact_for_persistence,
        )

        settings = {
            k: v
            for k, v in config.items()
            if k not in {"_execution_id", "candidate_root", "process_root"}
        }
        env = config.get("tool_session", {}).get("server", {}).get("env", {})
        if environment_credentials:
            # Identity uses credential fields, independently of their values.
            public = _redact_for_persistence(settings)
            if env:
                public_env = public["tool_session"]["server"]["env"]
                for name in env:
                    if _looks_sensitive_key(name, environment=True):
                        public_env[name] = "<redacted>"
        else:
            credentials = (config.get("api_key"),) + tuple(
                value
                for name, value in env.items()
                if _looks_sensitive_key(name) or name.lower() == "token"
            )
            public = redact_payload(settings, credentials=credentials)
        return (
            "sha256:"
            + hashlib.sha256(
                json.dumps(
                    public, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode()
            ).hexdigest()
        )

    def execution_identity(self):
        return self.configuration_identity(self.config)

    def campaign_execution_identity(self):
        """Exclude credential bindings for the new frozen-campaign contract."""
        return self.configuration_identity(self.config, environment_credentials=True)

    def validate_resume(self, manifest, *, has_results):
        if has_results and self.config.get("tool_session", {}).get("files"):
            raise ValueError(
                "Pi JSON file bindings use mutable references; saved results cannot "
                "be reused safely. Use a new run_id, or create a new campaign plan "
                "with a new campaign_id."
            )

    def solve(self, task, sandbox=None):
        if "tool_session" not in self.config:
            return super().solve(task, sandbox)
        if sandbox is not None:
            raise ValueError(
                "Pi owns its task runtime; an additional sandbox is unsupported"
            )
        import time
        from dataclasses import asdict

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
