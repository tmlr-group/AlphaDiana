"""Admit a frozen native generation before constructing Core's provider client."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import asdict
from datetime import datetime, timezone
from urllib.parse import urlsplit

from alphacore.generation import (
    GenerationRequest,
    OpenAICompatibleGenerationBackend,
    SamplingOptions,
)

from alphadiana.results.review import contracts


class GenerationControl:
    def __init__(self, cancel=None, seconds=60):
        self.cancel = cancel or threading.Event()
        self.deadline = time.monotonic() + seconds

    def check(self):
        if self.cancel.is_set():
            raise InterruptedError("generation was cancelled")
        if self.remaining_seconds() <= 0:
            raise TimeoutError("generation admission deadline expired")

    def remaining_seconds(self):
        return max(0.0, self.deadline - time.monotonic())


def connection(value):
    required = {
        "name",
        "base_url",
        "model",
        "credential_ref",
        "allowed_models",
        "capabilities",
    }
    if not isinstance(value, dict) or set(value) != required:
        raise ValueError(
            "connection requires name, base_url, model, credential_ref, allowed_models and capabilities"
        )
    contracts.text(value["name"], "connection name")
    url = urlsplit(value["base_url"])
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError(
            "connection must use an http(s) base URL without embedded credentials/query"
        )
    if not isinstance(value["credential_ref"], str) or not re.fullmatch(
        r"[A-Z][A-Z0-9_]{2,127}", value["credential_ref"]
    ):
        raise ValueError(
            "connection requires a server-side credential environment reference"
        )
    if (
        not isinstance(value["allowed_models"], list)
        or not value["allowed_models"]
        or any(not isinstance(m, str) or not m for m in value["allowed_models"])
        or value["model"] not in value["allowed_models"]
    ):
        raise ValueError("selected model is outside the connection's admitted models")
    caps = value["capabilities"]
    if (
        not isinstance(caps, dict)
        or set(caps) != {"stream", "tools", "structured_output"}
        or any(type(v) is not bool for v in caps.values())
    ):
        raise ValueError("connection capability flags must be explicit booleans")
    return value


def budget(value, *, calls):
    if not isinstance(value, dict) or set(value) != {
        "max_calls",
        "max_output_tokens",
        "deadline_seconds",
    }:
        raise ValueError(
            "budget requires max_calls, max_output_tokens and deadline_seconds"
        )
    if type(value["max_calls"]) is not int or not calls <= value["max_calls"] <= 100:
        raise ValueError("generation count exceeds admitted call budget")
    if (
        type(value["max_output_tokens"]) is not int
        or not 1 <= value["max_output_tokens"] <= 4096
    ):
        raise ValueError("output token budget must be 1–4096")
    if (
        type(value["deadline_seconds"]) is not int
        or not 1 <= value["deadline_seconds"] <= 600
    ):
        raise ValueError("deadline must be 1–600 seconds")
    return value


def admit(manifest, limits, *, request_id):
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"sha256", "content"}
        or contracts.digest(manifest["content"]) != manifest["sha256"]
    ):
        raise ValueError("resolved generation manifest digest changed")
    content = manifest["content"]
    if set(content) != {"assets", "connection"}:
        raise ValueError("generation manifest requires resolved assets and connection")
    assets, provider = content["assets"], content["connection"]
    if (
        not isinstance(assets, dict)
        or set(assets) != {"sha256", "content"}
        or contracts.digest(assets["content"]) != assets["sha256"]
    ):
        raise ValueError("resolved asset digest changed")
    connection(provider["content"])
    if contracts.digest(provider["content"]) != provider["sha256"]:
        raise ValueError("frozen connection digest changed")
    budget(limits, calls=1)
    settings = dict(assets["content"]["config"])
    if (
        settings.get("model", provider["content"]["model"])
        != provider["content"]["model"]
    ):
        raise ValueError("prompt model conflicts with frozen connection")
    max_tokens = settings.get("max_tokens", limits["max_output_tokens"])
    if (
        type(max_tokens) is not int
        or not 1 <= max_tokens <= limits["max_output_tokens"]
    ):
        raise ValueError("prompt exceeds output token budget")
    tools = settings.get("tools", [])
    caps = provider["content"]["capabilities"]
    if not isinstance(tools, list) or len(tools) > 32 or (tools and not caps["tools"]):
        raise ValueError("connection does not admit these tools")
    for tool in tools:
        if (
            not isinstance(tool, dict)
            or tool.get("type") != "function"
            or not isinstance(tool.get("function"), dict)
        ):
            raise ValueError("tools must use explicit function schemas")
        function = tool["function"]
        contracts.text(function.get("name"), "tool name")
        from jsonschema import Draft202012Validator

        Draft202012Validator.check_schema(function.get("parameters", {}))
    if settings.get("tool_choice") is not None and (
        not isinstance(settings["tool_choice"], str)
        or settings["tool_choice"] not in {"none", "auto", "required"}
    ):
        raise ValueError("unsupported tool-choice policy")
    if settings.get("tool_choice") in {"auto", "required"} and not tools:
        raise ValueError("tool choice requires tool schemas")
    response_format = settings.get("response_format")
    if response_format is not None:
        if (
            not caps["structured_output"]
            or not isinstance(response_format, dict)
            or response_format.get("type") not in {"json_object", "json_schema"}
        ):
            raise ValueError("structured output is unavailable on this connection")
        if response_format["type"] == "json_schema":
            from jsonschema import Draft202012Validator

            Draft202012Validator.check_schema(response_format["json_schema"]["schema"])
    messages = assets["content"]["messages"]
    if (
        not isinstance(messages, list)
        or not messages
        or len(contracts.canonical(messages).encode()) > 2 * 1024 * 1024
    ):
        raise ValueError(
            "resolved messages are missing or exceed context size admission"
        )
    return GenerationRequest(
        request_id=request_id,
        model=provider["content"]["model"],
        messages=messages,
        sampling=SamplingOptions(
            temperature=settings.get("temperature", 0),
            max_tokens=max_tokens,
            top_p=settings.get("top_p", 1),
        ),
        tools=tools,
        tool_choice=settings.get("tool_choice"),
        provider_options={"response_format": response_format}
        if response_format
        else {},
    )


def _client(**options):
    from openai import DefaultHttpxClient, OpenAI

    transport = DefaultHttpxClient(trust_env=False, follow_redirects=False)
    try:
        return OpenAI(http_client=transport, **options)
    except BaseException:
        transport.close()
        raise


def generate(manifest, limits, *, request_id, secret, control=None, observer=None):
    request = admit(manifest, limits, request_id=request_id)
    if not isinstance(secret, str) or not secret:
        raise ValueError("connection credential reference is unavailable")
    provider = manifest["content"]["connection"]["content"]
    control = control or GenerationControl(seconds=limits["deadline_seconds"])
    control.check()
    started = time.monotonic()
    execution_started_at = datetime.now(timezone.utc).isoformat()
    backend = OpenAICompatibleGenerationBackend(
        base_url=provider["base_url"],
        api_key=secret,
        client_factory=_client,
        max_retries=0,
        timeout=min(60, limits["deadline_seconds"]),
        stream=provider["capabilities"]["stream"],
        event_observer=observer,
        execution_control=control,
    )
    try:
        response = backend.generate(request)
    finally:
        backend.close()
    result = {
        "request_id": response.request_id,
        "content": response.content,
        "reasoning_content": response.reasoning_content,
        "finish_reason": response.finish_reason,
        "tool_calls": [asdict(c) for c in response.tool_calls],
        "usage": dict(response.usage),
        "backend_metadata": dict(response.backend_metadata),
        "seconds": time.monotonic() - started,
        "execution_started_at": execution_started_at,
        "clock_basis": "client_generation_start",
        "manifest_sha256": manifest["sha256"],
        "trainable": response.is_trainable,
    }
    settings = manifest["content"]["assets"]["content"]["config"]
    if settings.get("response_format"):
        import json

        from jsonschema import ValidationError, validate

        try:
            parsed = json.loads(response.content)
            if settings["response_format"]["type"] == "json_object" and not isinstance(
                parsed, dict
            ):
                raise ValueError("Structured response must be a JSON object")
            if settings["response_format"]["type"] == "json_schema":
                validate(parsed, settings["response_format"]["json_schema"]["schema"])
        except (ValueError, TypeError, RecursionError, ValidationError) as error:
            result["validation_error"] = (
                f"Invalid structured response ({type(error).__name__})"
            )
    # A provider may report absent usage; preserve it rather than inventing zero.
    contracts.canonical(result)
    return result
