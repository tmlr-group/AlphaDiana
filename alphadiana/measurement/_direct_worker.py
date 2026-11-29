"""Private subprocess boundary for a bounded, single direct model request."""

from __future__ import annotations

import json
import sys

from openai import OpenAI


def main() -> None:
    payload = json.load(sys.stdin)
    secret = payload["api_key"]
    try:
        with OpenAI(
            api_key=secret or "keyless",
            base_url=payload["api_base"],
            timeout=payload["timeout"],
            max_retries=0,
        ) as client:
            raw = client.chat.completions.create(**payload["request"])
        encoded = json.dumps({"response": raw.model_dump(mode="json")})
        if len(encoded.encode()) > 8_000_000:
            raise ValueError("Provider response exceeds the measurement output limit")
        print(encoded)
    except Exception as exc:
        detail = str(exc)
        if secret:
            detail = detail.replace(secret, "[REDACTED]")
        print(json.dumps({"error_type": type(exc).__name__, "error": detail[:4000]}))


if __name__ == "__main__":
    main()
