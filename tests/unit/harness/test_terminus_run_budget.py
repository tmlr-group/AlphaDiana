"""Terminus study limits and double completion confirmation."""

import pytest

from alphadiana.harness.terminus2.budget import TerminusRunBudget


def test_requires_two_consecutive_completion_requests():
    budget = TerminusRunBudget()
    assert budget.completion_confirmed(True) is False
    assert budget.pending_completion is True
    assert budget.completion_confirmed(False) is False
    assert budget.completion_confirmed(True) is False
    assert budget.completion_confirmed(True) is True


def test_turn_and_command_caps_do_not_overspend():
    budget = TerminusRunBudget(max_turns=2, max_commands=3)
    budget.begin_turn()
    budget.admit_commands(2)
    budget.begin_turn()
    budget.admit_commands(1)
    with pytest.raises(RuntimeError, match="turn limit"):
        budget.begin_turn()
    with pytest.raises(RuntimeError, match="command-call limit"):
        budget.admit_commands(1)
    assert budget.as_dict()["turns"] == 2
    assert budget.as_dict()["commands"] == 3
