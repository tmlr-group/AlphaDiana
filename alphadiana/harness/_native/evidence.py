"""Preserve partial native protocol evidence without inventing a scored answer."""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

from alphadiana.harness.base import AgentResponse


def _partial_response(payload, *, runtime_metadata, isolation, elapsed, credentials):
    """Retain observed protocol evidence without turning failure into an answer."""
    from alphadiana.results.store import _redact_for_persistence

    def redact(value):
        if isinstance(value, str):
            for credential in credentials:
                if isinstance(credential, str) and credential:
                    value = value.replace(credential, "<redacted>")
            return value
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            return {key: redact(item) for key, item in value.items()}
        return value

    retained = redact(_redact_for_persistence(payload))
    fields = retained if isinstance(retained, dict) else {}
    trajectory = fields.get("trajectory")
    usage = fields.get("token_usage")
    return AgentResponse(
        answer=None,
        trajectory=trajectory
        if isinstance(trajectory, list) and all(isinstance(step, dict) for step in trajectory)
        else [],
        token_usage=usage if isinstance(usage, dict) else {},
        response_json={"native_partial_response": retained},
        finish_reason="native_protocol_failure",
        wall_time_sec=elapsed,
        metadata={**runtime_metadata, "native_partial": True},
        sandbox_metadata={"isolation_mode": isolation},
    )

# Retain historical trusted pickle and reflection paths through the compatibility alias.
_partial_response.__module__ = 'alphadiana.harness._internal.native_evidence'

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness._internal.native_evidence'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness._internal'), 'native_evidence', _sys.modules[__name__])
