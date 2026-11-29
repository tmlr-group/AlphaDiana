"""The smoke fixture must introduce only its declared deletion defect."""

import pytest

from scripts.validation.auditor_kvstore_cpu import make_defective_candidate


def test_fixture_replaces_only_the_delete_method_and_does_not_touch_reference():
    source = "header\n    bool Delete(uint64_t key) override {\n        return true;\n    }\n\n    // next\ntail"
    candidate, mutant = make_defective_candidate(source)
    assert "return map_.find(key) != map_.end();" in candidate
    assert candidate != mutant
    assert candidate.startswith("header\n") and candidate.endswith(
        "\n    // next\ntail"
    )
    assert "return true;" in source


def test_fixture_refuses_a_changed_upstream_method_shape():
    with pytest.raises(ValueError, match="Delete"):
        make_defective_candidate("unrelated source")
