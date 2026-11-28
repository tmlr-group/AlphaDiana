from __future__ import annotations

import secrets

WEAK_OPENCLAW_GATEWAY_TOKENS = frozenset(
    {
        "",
        "OPENCLAW",
        "openclaw",
        "test",
        "token",
        "default",
        "changeme",
        "secret",
    }
)


def is_weak_openclaw_gateway_token(token: str | None) -> bool:
    return (token or "") in WEAK_OPENCLAW_GATEWAY_TOKENS


def generate_openclaw_gateway_token() -> str:
    return secrets.token_urlsafe(32)


def gateway_request_token(value: object = None) -> str:
    """Preserve configured authentication for an existing gateway."""
    token = str(value or "").strip()
    if not token or (token.startswith("${") and token.endswith("}")):
        return "OPENCLAW"
    return token


def resolve_openclaw_gateway_token(token: str | None = None) -> str:
    token = gateway_request_token(token)
    if not is_weak_openclaw_gateway_token(token):
        return token
    return generate_openclaw_gateway_token()
