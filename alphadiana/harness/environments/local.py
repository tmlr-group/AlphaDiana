"""Diana session contract over Core's shell-free local workspace mechanism."""

from collections.abc import Sequence

from alphacore.execution.local import LocalWorkspace
from alphadiana.harness.environments.base import ExecutionResult, Sandbox, SandboxSession
from alphadiana.harness.environments.registry import register_sandbox


class LocalSession(SandboxSession):
    """Adapt reusable workspace execution to Diana's evaluation result contract."""

    def __init__(self, workdir: str | None = None) -> None:
        self._workspace = LocalWorkspace(workdir, temp_prefix="alphadiana_local_")

    @property
    def session_id(self) -> str:
        return self._workspace.session_id

    def execute(self, command: str | Sequence[str]) -> ExecutionResult:
        result = self._workspace.execute(command)
        return ExecutionResult(result.exit_code, result.stdout, result.stderr, result.wall_time_sec)

    def upload(self, filename: str, content: bytes) -> None:
        self._workspace.upload(filename, content)

    def download(self, filename: str) -> bytes:
        return self._workspace.download(filename)

    def close(self) -> None:
        self._workspace.close()


@register_sandbox("local")
class LocalSandbox(Sandbox):
    """Sandbox provider that runs commands on the local machine."""

    def __init__(self) -> None:
        self._config: dict = {}

    @property
    def name(self) -> str:
        return "local"

    def setup(self, config: dict) -> None:
        self._config = config

    def create_session(self) -> LocalSession:
        workdir = self._config.get("workdir")
        return LocalSession(workdir=workdir)
