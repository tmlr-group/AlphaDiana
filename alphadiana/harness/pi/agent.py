"""Pi JSON CLI in a disposable Podman task container."""

from alphadiana.harness._internal.native_invocation import NativePodmanAgent
from alphadiana.workflows.components import AgentRegistry


class PiAgent(NativePodmanAgent):
    supports_training_capture = True
    name = "pi"


AgentRegistry.register("pi", PiAgent)
