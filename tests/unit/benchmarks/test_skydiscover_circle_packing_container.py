"""Independent numeric scoring rejects candidate score spoofing and unsafe objects."""

from types import SimpleNamespace
import sys

import pytest

from alphadiana.benchmarks.skydiscover import circle_packing_container as module
from alphacore.containers import (
    ContainerProgramResult,
    ContainerRuntimeError,
    DockerPythonRunner,
)


def test_setup_uses_core_runtime_with_the_existing_ownership_protocol():
    scorer = module.CirclePackingContainerScorer()
    scorer.setup({
        # Construction only resolves the executable; no process is launched.
        "container": {"image": "sha256:" + "a" * 64, "docker": sys.executable},
        "runtime_identity": {"image": "immutable", "kernel_limits": "verified"},
    })
    assert type(scorer.runner) is DockerPythonRunner
    assert scorer.runner.ownership.namespace == "hebe"
    assert scorer.runner.ownership.label == "org.alphahebe.container-owner"
    assert scorer.runner.ownership.identity_schema == "alphahebe.container-python.v1"


def packing():
    return [
        [[0.1 + 0.2 * i, 0.1 + 0.2 * j] for i in range(5) for j in range(5)] + [[0.02, 0.02]],
        [0.08] * 25 + [0.01],
        999999999,
    ]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda v: {"__reduce__": "execute-code"},
        lambda v: [v[0], v[1]],
        lambda v: [v[0][:-1], v[1], 0],
        lambda v: [v[0], [True] * 26, 0],
        lambda v: [v[0], [float("nan")] * 26, 0],
        lambda v: [v[0], [float("inf")] * 26, 0],
        lambda v: [[{"value": 0}, 0]] * 26,
    ],
)
def test_reject_nonprimitive_malformed_or_nonfinite_outputs(mutate):
    with pytest.raises(ValueError):
        module.validated_arrays(mutate(packing()))


def setup_scorer(tmp_path, monkeypatch, value, *, verdict=True, candidate_error=None):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(f"def validate_packing(centers, radii):\n    return {verdict!r}\n")
    monkeypatch.setattr(module, "_verify_checkout", lambda *a: (tmp_path, "revision"))
    monkeypatch.setattr(module, "_safe_path", lambda *a, **k: evaluator)
    monkeypatch.setattr(module, "_tree_digest", lambda *a: "digest")
    runtime = {"image": "immutable", "kernel_limits": "verified"}
    scorer = module.CirclePackingContainerScorer()
    scorer.runtime_identity = runtime
    scorer.runner = SimpleNamespace(
        preflight=lambda **kwargs: runtime,
        run=lambda *a, **k: ContainerProgramResult(
            value, candidate_error, "container", "image", 0.1
        ),
    )
    task = SimpleNamespace(
        ground_truth="protected",
        metadata={
            "repository_path": str(tmp_path),
            "revision": "revision",
            "evaluator": "evaluator.py",
            "evaluator_digest": "digest",
        },
    )
    response = SimpleNamespace(
        answer="def run_packing(): pass", metadata={"container_owner": "owner"}
    )
    return scorer, task, response


def test_recomputes_sum_instead_of_trusting_candidate_report(tmp_path, monkeypatch):
    scorer, task, response = setup_scorer(tmp_path, monkeypatch, packing())
    result = scorer.score(task, response)
    assert result.correct
    assert result.score == pytest.approx(2.01 / 2.635)
    assert result.metadata["metrics"]["sum_radii"] == pytest.approx(2.01)
    assert result.metadata["source_sha256"]
    assert result.metadata["packing_geometry"] == {"centers": packing()[0], "radii": packing()[1]}
    assert "999999999" not in str(result.metadata)


def test_geometry_verdict_overrides_candidate_claim(tmp_path, monkeypatch):
    scorer, task, response = setup_scorer(tmp_path, monkeypatch, packing(), verdict=False)
    result = scorer.score(task, response)
    assert not result.correct and result.score == 0
    assert "overlap" in result.metadata["candidate_error"]
    assert result.metadata["packing_geometry"]["centers"] == packing()[0]


def test_invalid_shape_emits_diagnostic_without_raw_geometry(tmp_path, monkeypatch):
    scorer, task, response = setup_scorer(tmp_path, monkeypatch, [[], [], "untrusted"])
    result = scorer.score(task, response)
    assert result.score == 0 and "shape" in result.metadata["candidate_error"]
    assert "packing_geometry" not in result.metadata


def test_runtime_identity_drift_rejected_before_candidate(tmp_path, monkeypatch):
    scorer, task, response = setup_scorer(tmp_path, monkeypatch, packing())
    scorer.runtime_identity = {"image": "different"}
    scorer.runner.run = lambda *a, **k: pytest.fail("Must not run candidate after drift")
    with pytest.raises(module.EvoXEvaluationError):
        scorer.score(task, response)


def test_runtime_failure_is_not_a_candidate_zero(tmp_path, monkeypatch):
    scorer, task, response = setup_scorer(tmp_path, monkeypatch, packing())

    def fail(*a, **k):
        raise ContainerRuntimeError("daemon unavailable")

    scorer.runner.run = fail
    with pytest.raises(module.EvoXEvaluationError):
        scorer.score(task, response)


def test_candidate_exception_is_measured_and_visible(tmp_path, monkeypatch):
    scorer, task, response = setup_scorer(
        tmp_path, monkeypatch, None, candidate_error="TypeError: invalid array shape"
    )
    result = scorer.score(task, response)
    assert not result.correct and result.score == 0
    assert result.metadata["candidate_error"] == "TypeError: invalid array shape"
