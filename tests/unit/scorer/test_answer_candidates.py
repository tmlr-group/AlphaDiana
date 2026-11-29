"""The published scorer import uses the runner's current extractor."""

from importlib import import_module


def test_published_answer_candidates_import_resolves_to_owner():
    published = import_module("alphadiana.scorer.answers")
    owner = import_module("alphadiana.scorer.answer_candidates")
    assert published is owner
