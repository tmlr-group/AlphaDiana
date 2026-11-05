"""DeepSeek SDK in a disposable Podman task container."""

from alphadiana.harness._internal.native_invocation import NativePodmanAgent
from alphadiana.workflows.components import AgentRegistry


class DeepSeekHarnessAgent(NativePodmanAgent):
    supports_training_capture = True
    name = "deepseek_harness"

    def _capture_class(self):
        from .training import DeepSeekCapture

        return DeepSeekCapture


AgentRegistry.register("deepseek_harness", DeepSeekHarnessAgent)
