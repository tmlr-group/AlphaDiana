"""Pi JSON CLI in a disposable Podman task container."""

from alphadiana.harness._native.invocation import NativePodmanAgent
from alphadiana.harness.registry import AgentRegistry


def _public_configuration_values(public):
    import json
    import re
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    from alphadiana.results.store import _looks_sensitive_key

    server = public.get("tool_session", {}).get("server", {})
    for name in server.get("env", {}):
        if _looks_sensitive_key(name, environment=True):
            server["env"][name] = "<redacted>"
    arguments, hide_next = [], False
    for value in server.get("args", []):
        flag = value.split("=", 1)[0]
        if hide_next:
            arguments.append("<redacted>")
            hide_next = False
        elif flag.startswith("-") and _looks_sensitive_key(
            flag.lstrip("-").replace("-", "_"), environment=True
        ):
            arguments.append(flag + "=<redacted>" if "=" in value else flag)
            hide_next = "=" not in value
        else:
            arguments.append(value)
    if "args" in server:
        server["args"] = arguments

    def public_urls(value):
        if isinstance(value, dict):
            return {key: public_urls(item) for key, item in value.items()}
        if isinstance(value, list):
            return [public_urls(item) for item in value]
        if isinstance(value, str) and "://" in value:
            pattern = r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+"
            matches = list(re.finditer(pattern, value))
            if not matches:
                return value
            if len(matches) != 1 or matches[0].span() != (0, len(value)):
                return re.sub(pattern, lambda match: public_urls(match.group()), value)
            try:
                url = urlsplit(value)
            except ValueError:
                return (
                    "<redacted malformed URL>"
                    if "@" in value or "?" in value
                    else value
                )
            host = (
                "<redacted>@" + url.netloc.rsplit("@", 1)[1]
                if "@" in url.netloc
                else url.netloc
            )
            query = urlencode(
                [
                    (
                        key,
                        "<redacted>"
                        if key.lower() == "key"
                        or _looks_sensitive_key(key, environment=True)
                        else public_urls(item),
                    )
                    for key, item in parse_qsl(url.query, keep_blank_values=True)
                ]
            )
            return urlunsplit((url.scheme, host, url.path, query, url.fragment))
        return value

    return {
        "schema": "alphadiana.pi-settings.v2",
        "settings": json.loads(json.dumps(public_urls(public), allow_nan=False)),
    }


class PiAgent(NativePodmanAgent):
    supports_training_capture = True
    name = "pi"

    @staticmethod
    def configuration_identity(config, *, environment_credentials=False):
        """Bind model/tool settings with the selected credential policy."""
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
        return _public_configuration_values(public)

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
        if "workspace_output_file" in self.config:
            return self._solve_with_output(task, sandbox)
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
            isolated=self.config.get("network_isolation") is True,
            remaining_timeout=self.config.get("timeout", 120),
        )
        try:
            with session:
                response = self._solve(task, tool_session=session, started=started)
            if session.config.get("allow_candidate_extensions", False):
                session.bind_candidate_tool_calls(
                    response.trajectory,
                    image_composition=response.response_json.get(
                        "mcp_candidate_composition"
                    ),
                )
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

    def _solve_with_output(self, task, sandbox):
        from dataclasses import replace
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from alphacore.storage import read_bytes

        name = self.config["workspace_output_file"]
        with TemporaryDirectory(prefix="diana-pi-output-") as directory:
            workspace = Path(directory).resolve(strict=True)
            response = self._solve(task, sandbox, retained_workspace=workspace)
            # This host-owned field attests the selected capture, not that a
            # file exists. Consumers can distinguish a miss from wrong wiring.
            response = replace(
                response, metadata={**response.metadata, "workspace_output_file": name}
            )
            if response.finish_reason == "timeout":
                return response
            try:
                content = read_bytes(workspace, name, limit=512 * 1024).decode("utf-8")
            except FileNotFoundError:
                return response
            except (OSError, ValueError) as exc:
                raise ValueError(
                    "Pi workspace output is not a bounded regular UTF-8 file"
                ) from exc
            return replace(response, workspace_file_contents={name: content})


AgentRegistry.register("pi", PiAgent)
