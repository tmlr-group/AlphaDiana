"""Harbor-free Terminus 2 command loop over Diana's TB2 sandbox."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent
from alphadiana.harness.sandboxes.terminal_bench2 import TerminalBench2ContainerMixin
from alphadiana.harness.terminus2.budget import TerminusRunBudget
from alphadiana.harness.terminus2.persistent_shell import PersistentShell
from alphadiana.harness.terminus2.terminus_json_plain_parser import (
    TerminusJSONPlainParser,
)

SYSTEM_PROMPT = """You solve command-line tasks in one persistent Linux shell.
Return one JSON object per response with:
{
  "analysis": "what the current terminal output shows",
  "plan": "what you will do next",
  "commands": [{"keystrokes": "command\\n", "duration": 1.0}],
  "task_complete": false
}
Commands are sent verbatim. End executable commands with a newline. Use short
durations and poll with an empty command list when needed. Do not claim success
without inspecting the resulting state. Set task_complete only when the task is
finished; the controller asks for a second confirmation before grading."""


@register_agent("terminus2_native")
class Terminus2NativeAgent(TerminalBench2ContainerMixin, Agent):
    name = "terminus2_native"
    version = "2"

    def setup(self, config: dict) -> None:
        if not isinstance(config, dict):
            raise TypeError("Terminus native config must be a mapping")
        self.config = dict(config)
        model = config.get("model") or os.environ.get("OPENAI_MODEL_NAME", "")
        api_base = config.get("api_base") or os.environ.get("OPENAI_BASE_URL", "")
        if not model or not api_base:
            raise ValueError("Terminus native requires model and api_base")
        self._model = str(model)
        self._api_base = str(api_base)
        self._api_key = str(
            config.get("api_key") or os.environ.get("OPENAI_API_KEY", "EMPTY")
        )
        raw_max_tokens = config.get("max_tokens", 32768)
        self._max_tokens = None if raw_max_tokens in (None, "") else int(raw_max_tokens)
        self._output_budget = str(config.get("output_budget", "fixed"))
        raw_context_limit = config.get("context_limit")
        self._context_limit = (
            None if raw_context_limit in (None, "") else int(raw_context_limit)
        )
        self._compaction_reserve_tokens = int(
            config.get("compaction_reserve_tokens", 0)
        )
        if self._output_budget not in {"fixed", "remaining_context"}:
            raise ValueError(
                "Terminus output_budget must be fixed or remaining_context"
            )
        if self._output_budget == "remaining_context":
            if self._context_limit is None:
                raise ValueError("remaining_context requires context_limit")
            if config.get("max_tokens") is not None:
                raise ValueError("remaining_context forbids a fixed max_tokens")
            if self._compaction_reserve_tokens >= self._context_limit:
                raise ValueError(
                    "compaction_reserve_tokens must be smaller than context_limit"
                )
        elif self._max_tokens is None:
            raise ValueError("fixed output_budget requires max_tokens")
        self._temperature = (
            None
            if config.get("temperature") in (None, "")
            else float(config["temperature"])
        )
        self._top_p = (
            None if config.get("top_p") in (None, "") else float(config["top_p"])
        )
        self._top_k = (
            None if config.get("top_k") in (None, "") else int(config["top_k"])
        )
        self._seed = None if config.get("seed") in (None, "") else int(config["seed"])
        self._enable_thinking = config.get("enable_thinking")
        self._command_timeout = float(config.get("command_timeout", 60))
        guidance = config.get("system_prompt")
        if guidance is not None and not isinstance(guidance, str):
            raise ValueError("Terminus system_prompt must be text")
        self._system_prompt = SYSTEM_PROMPT + (
            f"\n\nAdditional task guidance:\n{guidance.strip()}"
            if isinstance(guidance, str) and guidance.strip()
            else ""
        )
        self._parser = TerminusJSONPlainParser()
        self._setup_container_config(config)
        self._client = None

    def _get_client(self):
        if self._client is None:
            import httpx
            from openai import OpenAI

            self._client = OpenAI(
                base_url=self._api_base,
                api_key=self._api_key,
                http_client=httpx.Client(trust_env=False),
                max_retries=0,
            )
        return self._client

    def _request_kwargs(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        if self._output_budget == "remaining_context":
            body = {
                "model": self._model,
                "messages": messages,
                "add_generation_prompt": True,
            }
            if self._enable_thinking is not None:
                body["chat_template_kwargs"] = {
                    "enable_thinking": bool(self._enable_thinking)
                }
            tokenize_base = self._api_base.rstrip("/")
            if tokenize_base.endswith("/v1"):
                tokenize_base = tokenize_base[:-3]
            with httpx.Client(trust_env=False) as client:
                counted = client.post(
                    tokenize_base + "/tokenize",
                    json=body,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
                counted.raise_for_status()
                counted = counted.json()
            count = counted.get("count")
            capacity = counted.get("max_model_len")
            if (
                type(count) is not int
                or count < 0
                or type(capacity) is not int
                or capacity < self._context_limit
                or count >= self._context_limit
            ):
                raise ValueError(
                    "Provider /tokenize cannot establish remaining context"
                )
            budget = self._context_limit - count - self._compaction_reserve_tokens
            if budget <= 0:
                raise ValueError("No output space remains after compaction reserve")
            kwargs: dict[str, Any] = {"max_tokens": budget}
        else:
            kwargs = {"max_tokens": self._max_tokens}
        if self._temperature is not None:
            kwargs["temperature"] = self._temperature
        if self._top_p is not None:
            kwargs["top_p"] = self._top_p
        if self._seed is not None:
            kwargs["seed"] = self._seed
        extra = {}
        if self._top_k is not None:
            extra["top_k"] = self._top_k
        if self._enable_thinking is not None:
            extra["chat_template_kwargs"] = {
                "enable_thinking": bool(self._enable_thinking)
            }
        if extra:
            kwargs["extra_body"] = extra
        return kwargs

    def _open_shell(self, runtime) -> PersistentShell:
        return PersistentShell.for_container(
            runtime.container_engine,
            runtime.container_id,
            cwd=runtime.workdir,
            env=os.environ.copy(),
            timeout=self._command_timeout,
        )

    @staticmethod
    def _usage(response) -> dict[str, int]:
        raw = getattr(response, "usage", None)
        if raw is None:
            return {}
        values = {
            "prompt_tokens": getattr(raw, "prompt_tokens", None),
            "completion_tokens": getattr(raw, "completion_tokens", None),
            "total_tokens": getattr(raw, "total_tokens", None),
        }
        return {
            key: int(value)
            for key, value in values.items()
            if type(value) is int and value >= 0
        }

    def solve(self, task, sandbox=None) -> AgentResponse:
        if sandbox is not None:
            raise ValueError("Diana-native Terminus owns its TB2 task sandbox")
        started = time.monotonic()
        runtime = self._prepare_runtime(task, temp_prefix="tb2-terminus-native-")
        shell = None
        trajectory: list[dict[str, Any]] = []
        raw_parts: list[str] = []
        usage: dict[str, int] = {}
        budget = TerminusRunBudget(
            max_turns=int(self.config.get("max_turns", 40)),
            max_commands=int(self.config.get("max_commands", 60)),
        )
        messages = [
            {"role": "system", "content": self._system_prompt},
            {"role": "user", "content": f"Task:\n{task.problem}"},
        ]
        trajectory.extend(messages)
        verifier = None
        stop_reason = "turn_limit"
        try:
            shell = self._open_shell(runtime)
            initial = shell.run("pwd\n", duration=0.2)
            listing = shell.run("ls -la\n", duration=0.2)
            messages.append(
                {
                    "role": "user",
                    "content": f"Initial terminal state:\n{initial}\n{listing}",
                }
            )
            trajectory.append(messages[-1])
            client = self._get_client()
            solver_deadline = started + self._timeout_sec
            for _ in range(budget.max_turns):
                budget.begin_turn()
                remaining = solver_deadline - time.monotonic()
                if remaining <= 0:
                    stop_reason = "solver_timeout"
                    break
                try:
                    response = client.chat.completions.create(
                        model=self._model,
                        messages=messages,
                        timeout=remaining,
                        **self._request_kwargs(messages),
                    )
                except Exception as exc:
                    from httpx import TimeoutException
                    from openai import APITimeoutError

                    if isinstance(
                        exc, (APITimeoutError, TimeoutException, TimeoutError)
                    ):
                        stop_reason = "solver_timeout"
                        break
                    raise
                text = response.choices[0].message.content or ""
                raw_parts.append(text)
                messages.append({"role": "assistant", "content": text})
                trajectory.append({"role": "assistant", "content": text})
                for key, value in self._usage(response).items():
                    usage[key] = usage.get(key, 0) + value
                parsed = self._parser.parse_response(text)
                if parsed.error:
                    feedback = f"ERROR: {parsed.error}" + (
                        f"\nWARNINGS: {parsed.warning}" if parsed.warning else ""
                    )
                    messages.append({"role": "user", "content": feedback})
                    trajectory.append({"role": "user", "content": feedback})
                    continue
                try:
                    budget.admit_commands(len(parsed.commands))
                except RuntimeError as exc:
                    feedback = f"ERROR: {exc}. The controller will run the original verifier now."
                    messages.append({"role": "user", "content": feedback})
                    trajectory.append({"role": "user", "content": feedback})
                    stop_reason = "command_limit"
                    break
                outputs = []
                tool_calls = []
                timed_out = False
                for index, command in enumerate(parsed.commands, 1):
                    call_id = f"call_{budget.turns}_{index}"
                    tool_calls.append(
                        {
                            "id": call_id,
                            "name": "bash_command",
                            "input": {
                                "keystrokes": command.keystrokes,
                                "duration": command.duration,
                            },
                        }
                    )
                    try:
                        output = shell.run(
                            command.keystrokes,
                            duration=command.duration,
                        )
                    except TimeoutError:
                        output = (
                            f"[TIMEOUT after {self._command_timeout:g}s; "
                            "command terminated the rollout]"
                        )
                        stop_reason = "command_timeout"
                        timed_out = True
                        shell.close()
                        shell = None
                    outputs.append({"tool_use_id": call_id, "content": output})
                    if timed_out:
                        break
                trajectory[-1]["tool_calls"] = tool_calls
                observation = "\n".join(
                    f"$ {command.keystrokes.rstrip()}\n{result['content']}"
                    for command, result in zip(
                        parsed.commands[: len(outputs)], outputs, strict=True
                    )
                )
                if parsed.warning:
                    observation = f"WARNINGS:\n{parsed.warning}\n\n{observation}"
                if budget.completion_confirmed(parsed.is_task_complete):
                    stop_reason = "task_complete"
                    observation += "\n\nTask completion confirmed; grading now."
                    messages.append({"role": "user", "content": observation})
                    trajectory.append({"role": "user", "content": observation})
                    break
                if parsed.is_task_complete:
                    observation += (
                        "\n\nConfirm completion by returning task_complete=true again. "
                        "No further corrections are possible after confirmation."
                    )
                messages.append({"role": "user", "content": observation})
                trajectory.append({"role": "user", "content": observation})
                if timed_out:
                    break
            verifier = self._run_verifier_and_read_reward(
                runtime,
                timeout_sec=int(
                    task.metadata.get("timeout_sec", self._test_timeout_sec)
                ),
            )
            artifacts = self._collect_text_artifacts(
                {
                    "/terminal_bench2/terminus_native/task.md": runtime.helper_paths[
                        "task"
                    ],
                    "/terminal_bench2/terminus_native/trajectory.json": runtime.workdir
                    / "terminus-trajectory.json",
                }
            )
        except Exception as exc:
            partial = AgentResponse(
                answer=None,
                trajectory=trajectory,
                raw_output="\n---\n".join(raw_parts),
                token_usage=usage,
                wall_time_sec=time.monotonic() - started,
                finish_reason="error",
                metadata={
                    "native_runtime": "terminus2_native",
                    "error_type": type(exc).__name__,
                },
            )
            setattr(exc, "partial_response", partial)
            raise
        finally:
            if shell is not None:
                shell.close()
            self._cleanup_runtime(runtime)
        assert verifier is not None
        return AgentResponse(
            answer=verifier.reward,
            trajectory=trajectory,
            raw_output="\n---\n".join(raw_parts),
            token_usage=usage,
            wall_time_sec=time.monotonic() - started,
            finish_reason=("stop" if stop_reason == "task_complete" else "length"),
            metadata=self._build_metadata(
                runtime,
                reward=verifier.reward,
                rounds_used=budget.turns,
                runner="terminus2_native",
                extra={
                    "stop_reason": stop_reason,
                    "budget": budget.as_dict(),
                    "test_output": verifier.test_output,
                    "verifier_status": verifier.status,
                    "verifier_reward_observed": verifier.reward is not None,
                },
            ),
            request_messages=messages,
            response_json={"stop_reason": stop_reason, "budget": budget.as_dict()},
            workspace_file_contents={
                **artifacts,
                "terminus_trajectory.json": json.dumps(trajectory),
            },
            system_prompt=self._system_prompt,
        )

    def teardown(self) -> None:
        pass


__all__ = ["SYSTEM_PROMPT", "Terminus2NativeAgent"]
