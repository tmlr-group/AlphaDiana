"""Parse Terminus 2 JSON plain responses without Harbor.

Adapted from laude-institute/harbor v0.6.1 under Apache-2.0:
https://github.com/laude-institute/harbor/blob/v0.6.1/src/harbor/agents/terminus_2/terminus_json_plain_parser.py
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ParsedCommand:
    keystrokes: str
    duration: float


@dataclass(frozen=True)
class ParseResult:
    commands: tuple[ParsedCommand, ...]
    is_task_complete: bool
    error: str
    warning: str
    analysis: str = ""
    plan: str = ""


def _json_object(response: str) -> tuple[str, list[str]]:
    warnings = []
    start = end = None
    depth = 0
    in_string = False
    escaped = False
    for index, char in enumerate(response):
        if escaped:
            escaped = False
            continue
        if char == "\\" and in_string:
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0 and start is not None:
                end = index + 1
                break
    if start is None or end is None:
        return "", ["No valid JSON object found"]
    if response[:start].strip():
        warnings.append("Extra text detected before JSON object")
    if response[end:].strip():
        warnings.append("Extra text detected after JSON object")
    return response[start:end], warnings


def _complete(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return False


def _warning_text(warnings: list[str]) -> str:
    return "- " + "\n- ".join(warnings) if warnings else ""


class TerminusJSONPlainParser:
    """Parse one model response into a validated command batch."""

    required_fields = ("analysis", "plan", "commands")

    def parse_response(self, response: str) -> ParseResult:
        if not isinstance(response, str):
            raise TypeError("Terminus response must be text")
        content, warnings = _json_object(response)
        if not content:
            return ParseResult(
                (), False, "No valid JSON found in response", _warning_text(warnings)
            )
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            return ParseResult(
                (), False, f"Invalid JSON: {exc}", _warning_text(warnings)
            )
        if not isinstance(data, dict):
            return ParseResult(
                (), False, "Response must be a JSON object", _warning_text(warnings)
            )
        missing = [field for field in self.required_fields if field not in data]
        if missing:
            return ParseResult(
                (),
                False,
                f"Missing required fields: {', '.join(missing)}",
                _warning_text(warnings),
            )
        analysis, plan, command_rows = data["analysis"], data["plan"], data["commands"]
        if not isinstance(analysis, str):
            warnings.append("Field 'analysis' should be a string")
            analysis = ""
        if not isinstance(plan, str):
            warnings.append("Field 'plan' should be a string")
            plan = ""
        if not isinstance(command_rows, list):
            return ParseResult(
                (), False, "Field 'commands' must be an array", _warning_text(warnings)
            )
        commands = []
        for index, row in enumerate(command_rows, 1):
            if not isinstance(row, dict):
                return ParseResult(
                    (),
                    False,
                    f"Command {index} must be an object",
                    _warning_text(warnings),
                )
            keystrokes = row.get("keystrokes")
            if not isinstance(keystrokes, str):
                return ParseResult(
                    (),
                    False,
                    f"Command {index} requires string 'keystrokes'",
                    _warning_text(warnings),
                )
            duration = row.get("duration", 1.0)
            if (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration < 0
            ):
                warnings.append(f"Command {index}: invalid duration, using default 1.0")
                duration = 1.0
            unknown = set(row) - {"keystrokes", "duration"}
            if unknown:
                warnings.append(
                    f"Command {index}: unknown fields: {', '.join(sorted(unknown))}"
                )
            if index < len(command_rows) and not keystrokes.endswith(("\n", "\r")):
                warnings.append(
                    f"Command {index} should end with newline when followed by another command"
                )
            commands.append(ParsedCommand(keystrokes, min(float(duration), 60.0)))
        return ParseResult(
            tuple(commands),
            _complete(data.get("task_complete", False)),
            "",
            _warning_text(warnings),
            analysis,
            plan,
        )


__all__ = ["ParseResult", "ParsedCommand", "TerminusJSONPlainParser"]
