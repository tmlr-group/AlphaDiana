"""Model-visible request-local budget notices at the native provider boundary."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import sleep
from typing import Callable
from uuid import uuid4

import httpx

from alphadiana.harness.proxies.logprob_proxy import (
    LogprobCaptureProxy,
    normalize_openai_proxy_upstream,
)

NOTICE_PREFIX = "[Diana token budget] "


def prepare_notice(
    payload: dict, context_window: int, count_tokens: Callable[[dict], int]
) -> dict:
    """Label a pre-notice count, then count and cap the actual outbound request."""
    if type(context_window) is not int or context_window < 1:
        raise ValueError("context_window must be a positive integer")
    request = deepcopy(payload)
    messages = request.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("chat messages are required")
    if request.get("truncate_prompt_tokens") is not None:
        raise ValueError("prompt truncation conflicts with counted budget notices")
    keys = [
        key
        for key in ("max_tokens", "max_completion_tokens")
        if request.get(key) is not None
    ]
    if len(keys) != 1 or type(request[keys[0]]) is not int or request[keys[0]] < 1:
        raise ValueError("exactly one positive response cap is required")
    key = keys[0]
    requested = request[key]
    if (
        isinstance(messages[-1], dict)
        and messages[-1].get("role") == "user"
        and isinstance(messages[-1].get("content"), str)
        and messages[-1]["content"].startswith(NOTICE_PREFIX)
    ):
        messages.pop()
    if not messages:
        raise ValueError("budget notice requires original task messages")
    before = count_tokens(deepcopy(request))
    if type(before) is not int or not 0 < before < context_window:
        raise ValueError("input exhausts the configured context window")
    messages.append(
        {
            "role": "user",
            "content": (
                f"{NOTICE_PREFIX}Context window: {context_window} tokens. "
                f"Input before this notice: {before} tokens. "
                f"Remaining context before this notice: {context_window - before} tokens. "
                f"Requested per-response cap: {requested} tokens, including reasoning. "
                "The actual response is capped at the smaller of that limit and remaining context "
                "after counting this notice. Counts refresh on each request, including after compaction."
            ),
        }
    )
    actual = count_tokens(deepcopy(request))
    if type(actual) is not int or not 0 < actual < context_window:
        raise ValueError("input including the budget notice exhausts context")
    request[key] = min(requested, context_window - actual)
    return request


class TokenBudgetNoticeProxy:
    """Apply the Runner's solver policy without changing its declared identity."""

    def __init__(self, config: dict, directory: Path):
        self.enabled = config.get("token_budget_notice", True)
        if type(self.enabled) is not bool:
            raise ValueError("token_budget_notice must be boolean")
        window = config.get("context_window")
        if self.enabled and (type(window) is not int or window < 1):
            raise ValueError("token_budget_notice requires context_window")
        if not config.get("api_base") or not config.get("model"):
            raise ValueError("token_budget_notice requires model and api_base")
        self.context_window = window
        self.directory = Path(directory)
        self.upstream = normalize_openai_proxy_upstream(config["api_base"])
        self.upstream_key = config.get("api_key") or "EMPTY"
        self.api_key = token_urlsafe(32)
        self.records: list[dict] = []
        self.lock = Lock()
        self.proxy = LogprobCaptureProxy(
            config["api_base"],
            0,
            inject_logprobs=False,
            normalize_system_messages=False,
            capture_request_summary=True,
            upstream_api_key=self.upstream_key,
            proxy_api_key=self.api_key,
            client_timeout=config.get("timeout", 1800),
            trust_env=True,
            request_transform=self.prepare,
            allowed_post_paths=(
                "/v1/chat/completions",
                "/chat/completions",
                "/tokenize",
                "/v1/tokenize",
            )
            if self.enabled
            else None,
        )

    def start(self) -> None:
        self.proxy.start()

    @property
    def api_base(self) -> str:
        return self.proxy.local_url + "/v1"

    def prepare(self, payload: dict, client: httpx.Client) -> dict:
        if not self.enabled:
            result = deepcopy(payload)
            messages = result.get("messages")
            if (
                isinstance(messages, list)
                and len(messages) > 1
                and isinstance(messages[-1], dict)
                and messages[-1].get("role") == "user"
                and isinstance(messages[-1].get("content"), str)
                and messages[-1]["content"].startswith(NOTICE_PREFIX)
            ):
                messages.pop()
            return result
        observations = []

        def count(request):
            messages = deepcopy(request["messages"])
            for message in messages:
                if (
                    isinstance(message, dict)
                    and message.get("reasoning_content") is not None
                ):
                    message["reasoning"] = message.pop("reasoning_content")
            body = {
                "model": request["model"],
                "messages": messages,
                "add_generation_prompt": True,
            }
            for field in (
                "tools",
                "tool_choice",
                "mm_processor_kwargs",
                "chat_template_kwargs",
            ):
                if request.get(field) is not None:
                    body[field] = request[field]
            for attempt in range(3):
                try:
                    response = client.post(
                        self.upstream + "/tokenize",
                        json=body,
                        headers={"Authorization": "Bearer " + self.upstream_key},
                        timeout=30,
                    )
                    response.raise_for_status()
                    break
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 2:
                        raise
                except httpx.HTTPStatusError as error:
                    if (
                        error.response.status_code not in {429, 500, 502, 503, 504}
                        or attempt == 2
                    ):
                        raise
                sleep(0.25 * (attempt + 1))
            value = response.json()
            capacity, tokens = value.get("max_model_len"), value.get("count")
            if (
                type(capacity) is not int
                or capacity < self.context_window
                or type(tokens) is not int
                or tokens < 1
            ):
                raise ValueError(
                    "tokenizer count or serving context capacity is invalid"
                )
            observations.append(tokens)
            return tokens

        try:
            result = prepare_notice(payload, self.context_window, count)
        except Exception as error:
            record = {
                "schema": "diana.solver-token-budget.v1",
                "request_id": uuid4().hex,
                "stage": "failed_preparation",
                "error_type": type(error).__name__,
                "tokenize_counts": observations,
                "generation_forwarded": False,
            }
            if isinstance(error, httpx.HTTPStatusError):
                record["upstream_status"] = error.response.status_code
            with self.lock:
                self.records.append(record)
            raise
        key = (
            "max_completion_tokens"
            if result.get("max_completion_tokens") is not None
            else "max_tokens"
        )
        record = {
            "schema": "diana.solver-token-budget.v1",
            "request_id": uuid4().hex,
            "stage": "prepared",
            "context_window": self.context_window,
            "input_tokens_before_notice": observations[0],
            "prompt_tokens": observations[-1],
            "remaining_tokens": self.context_window - observations[-1],
            "requested_output_tokens": payload[key],
            "effective_output_tokens": result[key],
            "canonical_request_sha256": sha256(
                json.dumps(result, sort_keys=True).encode()
            ).hexdigest(),
        }
        with self.lock:
            self.records.append(record)
        return result

    def stop(self) -> None:
        self.proxy.stop()
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.lock:
            content = "".join(
                json.dumps(row, sort_keys=True) + "\n" for row in self.records
            )
        (self.directory / "solver-token-budget.jsonl").write_text(content)
