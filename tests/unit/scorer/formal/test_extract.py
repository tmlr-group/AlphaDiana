"""Shared boxed-answer extraction used by the scorer, package, and verifier."""

from __future__ import annotations

import json

from alphadiana.scorer.formal import extract_boxed_answer, extract_final_answer


def test_extracts_simple_boxed_value() -> None:
    assert extract_boxed_answer("Work: 40 + 2 = 42. \\boxed{42}") == "42"


def test_last_box_wins_when_multiple() -> None:
    assert extract_boxed_answer("First \\boxed{7}, on reflection \\boxed{42}") == "42"


def test_nested_latex_box_is_extracted_whole() -> None:
    assert extract_boxed_answer("Final: \\boxed{\\text{204}}") == "204"


def test_frac_box_is_kept_whole() -> None:
    # A \frac is unscoreable by the integer checker, which is safe (checker returns None).
    assert extract_boxed_answer("\\boxed{\\frac{408}{2}}") == "\\frac{408}{2}"


def test_unclosed_box_returns_none_not_truncated() -> None:
    assert extract_boxed_answer("oops \\boxed{204 and the rest is missing") is None


def test_no_box_or_empty_returns_none() -> None:
    assert extract_boxed_answer("I think it is 42.") is None
    assert extract_boxed_answer("") is None
    assert extract_boxed_answer(None) is None


# ---- extract_final_answer: the forgiving fallback used for no-box runs ----


def test_final_answer_prefers_box_over_prose() -> None:
    assert extract_final_answer("The answer is 7. On reflection \\boxed{42}") == "42"


def test_final_answer_from_explicit_statement_when_no_box() -> None:
    assert extract_final_answer("Long derivation...\nTherefore the final answer is 204.") == "204"
    assert extract_final_answer("...\nanswer = 371") == "371"
    assert extract_final_answer("...\nAnswer: 55") == "55"


def test_final_answer_from_trailing_standalone_integer_line() -> None:
    assert extract_final_answer("... so we get\n\n$204$") == "204"
    assert extract_final_answer("work work\n**113**") == "113"
    assert extract_final_answer("work\n204") == "204"


def test_final_answer_last_statement_wins() -> None:
    assert extract_final_answer("answer is 7 ... but actually the answer is 42") == "42"


def test_final_answer_ignores_midreasoning_and_years() -> None:
    # A number only mentioned mid-reasoning (not in the tail, not a standalone
    # line, no answer cue) is not surfaced.
    prose = "We consider 500 cases. " + ("filler. " * 200) + "The proof concludes here."
    assert extract_final_answer(prose) is None
    # A 4-digit year is out of the AIME 0-999 range and is not matched.
    assert extract_final_answer("This was first posed in\n2026") is None


def test_final_answer_none_when_no_candidate() -> None:
    assert extract_final_answer("") is None
    assert extract_final_answer(None) is None
    assert extract_final_answer("A purely prose conclusion with no number at the end.") is None


# ---- where to look: the thinking block and the answer block ----


def test_answer_after_think_beats_a_box_the_model_was_still_testing() -> None:
    """A boxed value inside <think> is a candidate, not a statement."""

    assert extract_final_answer("<think>try \\boxed{13}</think>\nThus \\boxed{42}.") == "42"
    assert extract_final_answer("<think>try \\boxed{13}</think>\nThe answer is 42.") == "42"
    assert extract_final_answer("<think>try \\boxed{13}</think>\n\n**42**") == "42"


def test_only_the_last_think_block_is_stripped() -> None:
    text = "<think>7</think>partial\n<think>13</think>\nFinal: \\boxed{42}"
    assert extract_final_answer(text) == "42"


def test_unclosed_think_block_is_read_whole() -> None:
    # A generation cut off mid-thought never opened a conclusion to prefer, so
    # refusing to look inside would lose an answer that is really there.
    assert extract_final_answer("<think>after work, \\boxed{42}") == "42"


def test_answer_block_wins_over_distractors_elsewhere() -> None:
    text = "We first tried \\boxed{13} and then 999.\n<answer>\\boxed{42}</answer>\nnote: 777"
    assert extract_final_answer(text) == "42"


def test_last_answer_block_wins() -> None:
    assert extract_final_answer("<answer>\\boxed{7}</answer><answer>\\boxed{42}</answer>") == "42"


def test_empty_answer_block_does_not_fall_back_to_the_surrounding_text() -> None:
    # The model pointed at the block; scoring a number it chose not to put
    # forward would credit an abandoned candidate.
    assert extract_final_answer("Along the way \\boxed{13}.\n<answer>see above</answer>") is None


def test_unclosed_answer_block_falls_back_to_the_enclosing_text() -> None:
    assert extract_final_answer("Therefore \\boxed{42}\n<answer>") == "42"


# ---- last resort: a JSON object the response ends with ----


def test_final_answer_from_the_json_object_a_solver_imitated() -> None:
    """The real AIME failure: a sibling role's JSON contract leaked into the solver."""

    text = '{\n  "reasoning": "... m + n = 252 + 25 = 277.",\n  "final_answer": 277\n}'
    assert extract_final_answer(text) == "277"


def test_json_tail_accepts_answer_key_and_fenced_and_boxed_values() -> None:
    assert extract_final_answer('Here it is:\n{"answer": "204"}') == "204"
    assert extract_final_answer('```json\n{"final_answer": 42}\n```') == "42"
    assert extract_final_answer('{"final_answer": "\\\\boxed{31}"}') == "31"


def test_json_tail_is_refused_when_it_is_not_a_scalar_declaration() -> None:
    assert extract_final_answer('{"final_answer": [1, 2]}') is None
    assert extract_final_answer('{"final_answer": {"value": 3}}') is None
    assert extract_final_answer('{"final_answer": null}') is None
    assert extract_final_answer('{"verdict": "pass"}') is None
    # Not an object at all, just prose that mentions braces.
    assert extract_final_answer("Consider the set {1, 2, 3}") is None
    # Malformed: a partial object is not a declaration.
    assert extract_final_answer('{"final_answer": 277,}') is None


def test_a_stated_answer_beats_the_json_tail_of_the_same_response() -> None:
    text = 'Therefore \\boxed{42}.\n{"final_answer": 13}'
    assert extract_final_answer(text) == "42"


def test_declared_json_key_beats_prose_inside_its_own_reasoning_field() -> None:
    """The exact shape the live model produced: working and key in one object.

    A solver imitating a sibling role's JSON contract writes its reasoning into
    the same object, so the prose layers see "the answer is 12" well inside the
    600-character conclusion. A keyed declaration is deliberate and those layers
    are guesses, so the key must win.
    """

    text = json.dumps(
        {
            "reasoning": "Dividing gives m/n = 252/25, so the answer is 12 before correction.",
            "final_answer": 277,
        },
        indent=2,
    )
    assert "the answer is 12" in text[-600:]
    assert extract_final_answer(text) == "277"


def test_json_tail_still_loses_to_the_marker_the_prompt_asked_for() -> None:
    text = '{"reasoning": "and so \\\\boxed{42}", "final_answer": 13}'
    assert extract_final_answer(text) == "42"
