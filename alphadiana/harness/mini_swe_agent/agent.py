"""Run mini-SWE-agent 2.4.6 against one SWE-bench instance."""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from uuid import uuid4

import yaml
from alphacore.execution.container_runtime.podman_socket import podman_socket_env

from alphadiana.harness._native.process import run_native
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent


def _usage(trajectory: dict) -> dict[str, int]:
    totals = {"prompt_tokens": 0, "completion_tokens": 0}
    for message in trajectory.get("messages", []):
        extra = message.get("extra", {})
        usage = (extra.get("response") or {}).get("usage") or {}
        for key in totals:
            value = usage.get(key)
            if type(value) is int and value >= 0:
                totals[key] += value
    if not any(totals.values()):
        return {}
    totals["total_tokens"] = totals["prompt_tokens"] + totals["completion_tokens"]
    return totals


def _history(trajectory: dict) -> list[dict]:
    projected = []
    for message in trajectory.get("messages", []):
        role = str(message.get("role", ""))
        if role not in {"system", "user", "assistant", "tool"}:
            continue
        projected.append(
            {
                "role": role,
                "content": message.get("content", ""),
            }
        )
    return projected


@register_agent("mini_swe_agent")
class MiniSWEAgent(Agent):
    name = "mini_swe_agent"
    version = "2.4.6"

    def setup(self, config: dict) -> None:
        self.config = dict(config)
        self.model = str(config.get("api_model") or config.get("model") or "").strip()
        self.api_base = str(config.get("api_base") or "").strip()
        self.dataset = str(
            config.get("dataset") or "princeton-nlp/SWE-Bench_Lite"
        ).strip()
        self.split = str(config.get("split") or "test").strip()
        self.executable = str(
            config.get("executable") or shutil.which("mini-extra") or ""
        ).strip()
        self.output = Path(
            config.get("output_dir") or "results/mini-swe-agent-v2"
        ).resolve()
        if self.model:
            self.model = self.model.removeprefix("openai/")
        if not self.model or not self.api_base:
            raise ValueError("mini-SWE-agent requires explicit model and api_base")
        if not self.executable:
            raise ValueError("mini-SWE-agent requires the mini-extra executable")
        self.output.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _runtime_config(self, path: Path) -> None:
        model_kwargs = {
            "api_base": self.api_base,
            "drop_params": True,
            "parallel_tool_calls": True,
        }
        for key in ("temperature", "top_p", "max_tokens"):
            if self.config.get(key) is not None:
                model_kwargs[key] = self.config[key]
        if (
            self.config.get("top_k") is not None
            or self.config.get("enable_thinking") is not None
        ):
            extra_body = {}
            if self.config.get("top_k") is not None:
                extra_body["top_k"] = self.config["top_k"]
            if self.config.get("enable_thinking") is not None:
                extra_body["chat_template_kwargs"] = {
                    "enable_thinking": bool(self.config["enable_thinking"])
                }
            model_kwargs["extra_body"] = extra_body
        agent_config = {
            "step_limit": int(self.config.get("max_turns", 40)),
            "cost_limit": 0,
            "wall_time_limit_seconds": int(self.config.get("timeout_sec", 1800)),
        }
        if self.config.get("system_prompt"):
            agent_config["system_template"] = self.config["system_prompt"]
        path.write_text(
            yaml.safe_dump(
                {
                    "agent": agent_config,
                    "model": {
                        "model_name": f"openai/{self.model}",
                        "model_kwargs": model_kwargs,
                        "cost_tracking": "ignore_errors",
                    },
                    "environment": {
                        "environment_class": "docker",
                        "executable": str(
                            self.config.get("container_engine", "podman")
                        ),
                        "run_args": ["--rm", "--user", "0:0"],
                        "cwd": "/testbed",
                        "timeout": int(self.config.get("command_timeout", 120)),
                    },
                },
                sort_keys=False,
            )
        )

    def solve(self, task, sandbox=None) -> AgentResponse:
        if sandbox is not None:
            raise ValueError("mini-SWE-agent owns its Docker task environment")
        instance_id = task.metadata.get("instance_id")
        if not isinstance(instance_id, str) or not instance_id:
            raise ValueError("mini-SWE-agent requires task metadata.instance_id")
        started = time.monotonic()
        directory = self.output / uuid4().hex
        directory.mkdir(mode=0o700)
        runtime_config = directory / "mini-runtime.yaml"
        self._runtime_config(runtime_config)
        trajectory_path = directory / "trajectory.json"
        argv = [
            self.executable,
            "swebench-single",
            "--instance",
            instance_id,
            "--subset",
            self.dataset,
            "--split",
            self.split,
            "--model",
            f"openai/{self.model}",
            "--output",
            str(trajectory_path),
            "--config",
            "swebench.yaml",
            "--config",
            str(runtime_config),
            "--yolo",
            "--exit-immediately",
            "--cost-limit",
            "0",
        ]
        env = dict(os.environ, OPENAI_API_KEY=self.config.get("api_key", "EMPTY"))
        if str(self.config.get("container_engine", "podman")) == "podman":
            env.update(podman_socket_env(self.config.get("podman_socket") or None))
        run_native(
            argv,
            cwd=directory,
            env=env,
            log=directory / "native.log",
            timeout=float(self.config.get("timeout_sec", 1800)),
        )
        if not trajectory_path.is_file():
            raise RuntimeError(
                f"mini-SWE-agent produced no trajectory; evidence: {directory}"
            )
        trajectory = json.loads(trajectory_path.read_text())
        info = trajectory.get("info", {})
        submission = info.get("submission", "")
        if not isinstance(submission, str):
            raise ValueError("mini-SWE-agent submission must be text")
        raw_output = "\n".join(
            str(message.get("content", ""))
            for message in trajectory.get("messages", [])
            if message.get("role") == "assistant"
        )
        return AgentResponse(
            answer=submission,
            trajectory=_history(trajectory),
            raw_output=raw_output,
            token_usage=_usage(trajectory),
            wall_time_sec=time.monotonic() - started,
            finish_reason="stop" if submission else "length",
            metadata={
                "native_runtime": "mini_swe_agent",
                "native_version": "2.4.6",
                "native_output_dir": str(directory),
                "exit_status": info.get("exit_status", ""),
                "instance_id": instance_id,
            },
            workspace_file_contents={
                "mini_swe_agent_trajectory.json": trajectory_path.read_text()
            },
        )

    def teardown(self) -> None:
        pass
