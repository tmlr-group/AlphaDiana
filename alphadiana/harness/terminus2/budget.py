"""Terminus 2 study limits and completion confirmation state."""

from __future__ import annotations


class TerminusRunBudget:
    """Bound assistant turns and admitted command calls for one task."""

    def __init__(self, *, max_turns: int = 40, max_commands: int = 60):
        for name, value in (("max_turns", max_turns), ("max_commands", max_commands)):
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        self.max_turns = max_turns
        self.max_commands = max_commands
        self.turns = 0
        self.commands = 0
        self.pending_completion = False

    def begin_turn(self) -> None:
        if self.turns >= self.max_turns:
            raise RuntimeError("Terminus reached its assistant-turn limit")
        self.turns += 1

    def admit_commands(self, count: int) -> None:
        if type(count) is not int or count < 0:
            raise ValueError("command count must be a nonnegative integer")
        if self.commands + count > self.max_commands:
            raise RuntimeError("Terminus reached its command-call limit")
        self.commands += count

    def completion_confirmed(self, requested: bool) -> bool:
        """Terminus exits only after two consecutive completion requests."""
        if requested and self.pending_completion:
            self.pending_completion = False
            return True
        self.pending_completion = requested
        return False

    def as_dict(self) -> dict[str, int | bool]:
        return {
            "turns": self.turns,
            "max_turns": self.max_turns,
            "commands": self.commands,
            "max_commands": self.max_commands,
            "pending_completion": self.pending_completion,
        }


__all__ = ["TerminusRunBudget"]
