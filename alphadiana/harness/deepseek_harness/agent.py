"""DeepSeek SDK in a disposable container or an explicitly owned host process."""

from alphadiana.harness._native.invocation import NativePodmanAgent
from alphadiana.harness.registry import AgentRegistry


class DeepSeekHarnessAgent(NativePodmanAgent):
    supports_training_capture = True
    name = "deepseek_harness"

    def _capture_class(self):
        from .training import DeepSeekCapture

        return DeepSeekCapture


AgentRegistry.register("deepseek_harness", DeepSeekHarnessAgent)
