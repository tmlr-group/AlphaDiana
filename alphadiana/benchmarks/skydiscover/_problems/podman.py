"""Run the pinned EvoX container evaluator through Podman."""

import logging
import subprocess
import uuid

from skydiscover.evaluation.container_evaluator import ContainerizedEvaluator
from skydiscover.evaluation.evaluation_result import EvaluationResult

logger = logging.getLogger(__name__)


class PodmanEvaluator(ContainerizedEvaluator):
    """Keep upstream scoring and parsing; own only the container lifecycle."""

    def _podman(self, *arguments, input=None, timeout=30):
        return subprocess.run(
            ["podman", *arguments],
            input=input,
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout,
        )

    def _build_image(self):
        result = self._podman(
            "build", "--quiet", "--pull=false", self.benchmark_dir, timeout=600
        )
        lines = result.stdout.strip().splitlines()
        if not lines:
            raise RuntimeError("Podman did not return an evaluator image ID")
        return lines[-1]

    def _start_container(self):
        arguments = ["run", "--detach", "--rm", "--network", "none"]
        for key, value in self.env_vars.items():
            arguments.extend(["--env", f"{key}={value}"])
        arguments.extend(["--entrypoint", "sleep", self.image_tag, "infinity"])
        container = self._podman(*arguments).stdout.strip()
        if not container:
            raise RuntimeError("Podman did not return an evaluator container ID")
        return container

    def _run_container(self, program_solution, mode):
        candidate = f"/tmp/{uuid.uuid4().hex}{self.program_suffix}"
        try:
            self._podman(
                "exec",
                "--interactive",
                self.container_id,
                "tee",
                candidate,
                input=program_solution,
            )
            arguments = ["exec"]
            for key, value in self.env_vars.items():
                arguments.extend(["--env", f"{key}={value}"])
            arguments.append(self.container_id)
            arguments.extend(self._evaluation_command(candidate, mode))
            try:
                process = self._podman(*arguments, timeout=self.config.timeout)
            except subprocess.TimeoutExpired:
                return EvaluationResult(metrics={"error": 0.0, "timeout": True})
            except subprocess.CalledProcessError as error:
                # Match the pinned evaluator: an executed program's failure is
                # a result, not an injection failure eligible for another run.
                return EvaluationResult(
                    metrics={"error": 0.0},
                    artifacts={
                        "stderr": error.stderr or "",
                        "exit_code": str(error.returncode),
                    },
                )
            result = self._parse_output(process.stdout)
            if process.stderr.strip():
                result.artifacts.setdefault("stderr", process.stderr)
            return result
        finally:
            self._cleanup("exec", self.container_id, "rm", "-f", candidate)

    def _evaluation_command(self, candidate, mode):
        return ["/benchmark/evaluate.sh", candidate, mode]

    def _cleanup(self, *arguments):
        try:
            self._podman(*arguments)
        except (OSError, subprocess.SubprocessError):
            # Cleanup must not replace the score/timeout, including in close().
            logger.warning("Podman cleanup failed: %s", arguments, exc_info=True)

    def close(self):
        container = getattr(self, "container_id", None)
        if container:
            self._cleanup("rm", "--force", container)
            self.container_id = None
