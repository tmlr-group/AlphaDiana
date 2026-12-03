"""Terminus 2 JSON plain format, independent of Harbor."""

from alphadiana.harness.terminus2.terminus_json_plain_parser import (
    TerminusJSONPlainParser,
)


def test_parses_commands_completion_and_warnings():
    parser = TerminusJSONPlainParser()
    result = parser.parse_response(
        """prefix
        {
          "analysis": "inspect",
          "plan": "list files",
          "commands": [
                {"keystrokes": "ls", "duration": 0.1},
            {"keystrokes": "cat file", "duration": 1}
          ],
          "task_complete": "yes"
        }
        suffix"""
    )
    assert result.error == ""
    assert result.is_task_complete is True
    assert result.analysis == "inspect"
    assert result.plan == "list files"
    assert [command.keystrokes for command in result.commands] == ["ls", "cat file"]
    assert result.commands[1].duration == 1.0
    assert "before JSON" in result.warning
    assert "after JSON" in result.warning
    assert "newline" in result.warning


def test_invalid_json_and_required_fields_fail_closed():
    parser = TerminusJSONPlainParser()
    invalid = parser.parse_response("{not json}")
    assert invalid.error.startswith("Invalid JSON")
    assert invalid.commands == ()
    missing = parser.parse_response('{"analysis":"a","plan":"p"}')
    assert "Missing required fields" in missing.error
    assert missing.commands == ()


def test_command_values_and_duration_are_bounded_without_execution():
    parser = TerminusJSONPlainParser()
    result = parser.parse_response(
        '{"analysis":"a","plan":"p","commands":['
        '{"keystrokes":"sleep 100\\n","duration":999,"extra":true}]}'
    )
    assert result.error == ""
    assert result.commands[0].duration == 60.0
    assert "unknown fields" in result.warning
    malformed = parser.parse_response(
        '{"analysis":"a","plan":"p","commands":[{"keystrokes":4,"duration":1}]}'
    )
    assert "keystrokes" in malformed.error
    assert malformed.commands == ()
