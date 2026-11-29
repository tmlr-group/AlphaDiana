"""Configuration tests for protected Bio ranking grading."""

from __future__ import annotations

import os

import pytest

from alphadiana.scorer.bio import (
    BioGradingConfig,
    load_packaged_bio_grading_config,
)


def test_packaged_config_builds_budget_and_digest_pinned_sandbox() -> None:
    config = load_packaged_bio_grading_config()

    assert config.validation_budget().remaining == 16
    assert config.digest.startswith("sha256:") and len(config.digest) == 71
    sandbox = config.sandbox.build(image=f"local/evaluator@sha256:{'a' * 64}")
    command = sandbox.command()

    assert "--network=none" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert command[-1] == f"local/evaluator@sha256:{'a' * 64}"


def test_sandbox_build_uses_portable_cpu_quota_when_affinity_is_unavailable(monkeypatch) -> None:
    config = load_packaged_bio_grading_config()
    monkeypatch.delattr(os, "sched_getaffinity", raising=False)

    sandbox = config.sandbox.build(image=f"local/evaluator@sha256:{'a' * 64}")

    assert sandbox.cpus == 1.0
    assert sandbox.cpu_affinity is None
    assert sandbox.command()[0] == "podman"


def test_bio_grading_config_rejects_unread_options() -> None:
    raw = {
        "type": "bio_perturb_hd",
        "options": {
            "metrics": {"budget_fraction": 0.05, "fdr_target": 0.2},
            "validation": {"max_calls": 16, "refund_failures": True},
            "sandbox": {
                "entrypoint": "/opt/perturb-hd/bin/evaluate",
                "timeout_seconds": 120,
                "max_input_bytes": 1024,
                "max_output_bytes": 1024,
                "memory": "1g",
                "pids_limit": 64,
            },
        },
    }

    with pytest.raises(ValueError, match="unknown keys"):
        BioGradingConfig.from_mapping(raw)
