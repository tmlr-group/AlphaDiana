"""Authenticated readiness policy shared by runtime and evaluation services."""

from __future__ import annotations

import httpx

from alphadiana.harness.openclaw.security import gateway_request_token


def gateway_probe_request(api_base: str, token: object) -> tuple[str, dict[str, str]]:
    return (
        f"{api_base.rstrip('/')}/models",
        {"Authorization": f"bearer {gateway_request_token(token)}"},
    )


def is_gateway_ready(response: httpx.Response) -> bool:
    # Some OpenClaw configurations do not expose the models route.
    if response.status_code in (404, 405):
        return True
    if response.status_code != 200:
        return False
    try:
        body = response.json()
    except ValueError:
        return True
    return not (isinstance(body, dict) and body.get("status") == "Failed")


def probe_gateway(api_base: str, token: object, *, timeout: float = 10.0) -> bool:
    url, headers = gateway_probe_request(api_base, token)
    response = httpx.get(url, headers=headers, timeout=timeout, trust_env=False)
    return is_gateway_ready(response)
