"""Retain raw SSE timing and terminal evidence without guessing token counts."""

import asyncio
import json
import time

import httpx


async def request(
    client,
    url,
    tenant,
    request_id,
    payload,
    *,
    cancel=False,
    first_content=None,
    records=None,
):
    started = time.monotonic()
    record = {
        "id": request_id,
        "tenant": tenant,
        "payload": payload,
        "started": started,
        "events": [],
        "outcome": "uncertain",
        "replica": None,
    }
    if records is not None:
        records.append(record)
    first = last = None
    terminal = False
    usage = None
    try:
        async with client.stream(
            "POST",
            url + "/chat/completions",
            json=payload,
            headers={
                "Authorization": "Bearer " + tenant + "-local-key",
                "X-Diana-Request": request_id,
            },
        ) as response:
            record["status"] = response.status_code
            record["replica"] = response.headers.get("x-alphacore-replica")
            record["model_revision"] = response.headers.get(
                "x-alphacore-model-revision"
            )
            if response.status_code != 200:
                record["error_body"] = (await response.aread()).decode(errors="replace")
                record["outcome"] = "http_error"
            else:
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    now = time.monotonic()
                    encoded = line[5:].strip()
                    if encoded == "[DONE]":
                        record["done_marker"] = True
                        continue
                    event = json.loads(encoded)
                    record["events"].append({"seconds": now - started, "event": event})
                    if event.get("model") not in (None, payload["model"]):
                        raise ValueError("gateway changed the requested logical model")
                    if event.get("error"):
                        raise ValueError("upstream stream error")
                    if event.get("usage"):
                        usage = event["usage"]
                    for choice in event.get("choices", []):
                        if choice.get("delta", {}).get("content"):
                            first = now if first is None else first
                            last = now
                            if first_content:
                                first_content.set()
                            if cancel:
                                record["outcome"] = "client_cancelled"
                                return record
                        terminal = terminal or choice.get("finish_reason") is not None
                tokens = (
                    usage.get("completion_tokens") if isinstance(usage, dict) else None
                )
                if (
                    not terminal
                    or first is None
                    or type(tokens) is not int
                    or not 0 < tokens <= payload["max_tokens"]
                ):
                    raise ValueError(
                        "missing terminal/usage/content or invalid output-token accounting"
                    )
                record.update(
                    outcome="completed",
                    completion_tokens=tokens,
                    usage=usage,
                    ttft_seconds=first - started,
                    tpot_seconds=(last - first) / (tokens - 1) if tokens > 1 else None,
                )
    except asyncio.CancelledError:
        record["outcome"] = "uncertain_cancelled"
        raise
    except (httpx.HTTPError, ValueError, asyncio.TimeoutError) as error:
        record["outcome"] = "partial_stream" if first is not None else "transport_error"
        record["error"] = f"{type(error).__name__}: {error}"
    finally:
        record["ended"] = time.monotonic()
        record["end_to_end_seconds"] = record["ended"] - started
    return record
