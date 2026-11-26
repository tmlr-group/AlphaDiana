"""Acceptance candidates must be independent, minimal and carry no labels."""

import re

from scripts.validation.auditor_cases.defects import DEFECTS, cases
from scripts.validation.prepare_auditor_acceptance import CASES

LABEL_WORDS = re.compile(r"defect|bug|resurrect|leak|race|mutant|wrong", re.IGNORECASE)


def test_every_case_has_one_neutral_task_id():
    assert set(CASES.values()) == set(cases())
    assert all(re.fullmatch(r"case_[a-z]", task_id) for task_id in CASES)


def test_defects_change_only_their_declared_sites():
    sources = cases()
    base = sources["correct_sharded"][0]
    for name, (_, _, edits) in DEFECTS.items():
        variant = sources["defect_" + name][0]
        assert variant != base
        restored = variant
        for old, new in edits:
            assert restored.count(new) == 1
            restored = restored.replace(new, old)
        assert restored == base


def test_candidate_sources_reveal_no_labels_or_reference_code():
    for case, (source, _, ground_truth) in cases().items():
        assert not LABEL_WORDS.search(source), case
        assert "ReferenceKVStore" not in source and "REFKV" not in source
        assert (ground_truth is None) == case.startswith("correct_")
