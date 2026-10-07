#!/usr/bin/env python3
"""Synthetic transport fixture. Never use against the real annotation database."""

import json
import os
from pathlib import Path
import sys
import time

args = sys.argv[1:]
if args == ["--version"]:
    print("synthetic-codex-1")
elif args == ["exec", "--help"]:
    print("--ignore-user-config --ignore-rules --ephemeral --output-schema")
elif args == ["login", "status"]:
    sys.exit(0 if os.environ.get("AUDIT_FAKE_LOGIN", "1") == "1" else 1)
else:
    request = json.load(sys.stdin)
    mode = os.environ.get("AUDIT_FAKE_MODE", "valid")
    if mode == "timeout":
        time.sleep(30)
    if mode == "exit":
        sys.exit(4)
    if mode == "tool":
        print(
            json.dumps(
                {"type": "item.completed", "item": {"type": "command_execution"}}
            )
        )
    response = {
        "actions": [
            {"action_id": request["actions"][0]["action_id"], "label": "Reasoning"}
        ]
    }
    if mode == "bad_id":
        response["actions"][0]["action_id"] = "wrong"
    destination = Path(args[args.index("--output-last-message") + 1])
    destination.write_text(json.dumps(response))
    print(
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {"input_tokens": 10, "output_tokens": 5},
            }
        )
    )
