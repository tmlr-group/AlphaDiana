"""Configuration and MetricRegistry tests for Bio expression-profile grading."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from alphadiana.measurement.registry import MetricRegistry
from alphadiana.scorer.bio import (
    BioProfileGradingConfig,
    load_packaged_bio_grading_config,
    load_packaged_profile_grading_config,
)
from alphadiana.workflows.setup.components import load_builtin_metrics


def _valid_raw() -> dict[str, object]:
    return {
        "type": "bio_profile_pred",
        "options": {
            "metrics": {
                "top_k_de": 20,
                "baselines": ["cell_mean", "train_mean"],
                "des_status": "deferred",
            },
            "validation": {"max_calls": 16},
            "sandbox": {
                "entrypoint": "/opt/profile-pred/bin/evaluate",
                "timeout_seconds": 120,
                "max_input_bytes": 536870912,
                "max_output_bytes": 65536,
                "memory": "4g",
                "pids_limit": 64,
            },
        },
    }


def test_packaged_profile_config_loads_and_reestimates_limits() -> None:
    profile_cfg = load_packaged_profile_grading_config()
    ranking_cfg = load_packaged_bio_grading_config()

    assert profile_cfg.type == "bio_profile_pred"
    assert profile_cfg.metrics.top_k_de == 20
    assert profile_cfg.metrics.baselines == ("cell_mean", "train_mean")
    assert profile_cfg.metrics.des_status == "deferred"
    assert profile_cfg.validation_budget().remaining == 16
    assert profile_cfg.sandbox.max_input_bytes == 512 * 1024 * 1024
    assert profile_cfg.sandbox.memory == "4g"
    assert profile_cfg.sandbox.max_input_bytes != ranking_cfg.sandbox.max_input_bytes
    assert profile_cfg.sandbox.max_output_bytes == 65536
    assert profile_cfg.digest.startswith("sha256:") and len(profile_cfg.digest) == 71

    # Regression check for F4: representative serialized initial + final batch
    # at 2,000 perturbations x 5,045 genes (~19.1 bytes/float => ~383.5 MB)
    # fits comfortably within max_input_bytes.
    sample_row_bytes = len(",".join(repr(1.2345678901234567 + g / 10000) for g in range(5045)))
    estimated_two_sub_bytes = 2 * 2000 * (sample_row_bytes + 16) + 512
    assert estimated_two_sub_bytes < profile_cfg.sandbox.max_input_bytes


def test_profile_config_digest_is_stable_and_sensitive_to_changes() -> None:
    first = BioProfileGradingConfig.from_mapping(_valid_raw())
    second = BioProfileGradingConfig.from_mapping(_valid_raw())
    assert first.digest == second.digest

    # Omitting optional des_status defaults to 'deferred' with the exact same digest.
    omitted_des = _valid_raw()
    del omitted_des["options"]["metrics"]["des_status"]  # type: ignore[index]
    assert BioProfileGradingConfig.from_mapping(omitted_des).digest == first.digest

    changed = _valid_raw()
    changed["options"]["metrics"]["top_k_de"] = 50  # type: ignore[index]
    assert BioProfileGradingConfig.from_mapping(changed).digest != first.digest


def test_profile_config_rejects_unknown_keys_and_bad_values() -> None:
    with pytest.raises(ValueError, match="unknown keys"):
        bad_top = _valid_raw()
        bad_top["extra"] = True
        BioProfileGradingConfig.from_mapping(bad_top)

    with pytest.raises(ValueError, match="unknown keys"):
        bad_metrics = _valid_raw()
        bad_metrics["options"]["metrics"]["energy_distance"] = True  # type: ignore[index]
        BioProfileGradingConfig.from_mapping(bad_metrics)

    with pytest.raises(ValueError, match="unknown keys"):
        bad_val = _valid_raw()
        bad_val["options"]["validation"]["refund_failures"] = True  # type: ignore[index]
        BioProfileGradingConfig.from_mapping(bad_val)

    with pytest.raises(ValueError, match="unknown keys"):
        bad_sandbox = _valid_raw()
        bad_sandbox["options"]["sandbox"]["network"] = "host"  # type: ignore[index]
        BioProfileGradingConfig.from_mapping(bad_sandbox)

    with pytest.raises(ValueError, match="bio_profile_pred"):
        wrong_type = _valid_raw()
        wrong_type["type"] = "bio_perturb_hd"
        BioProfileGradingConfig.from_mapping(wrong_type)

    with pytest.raises(ValueError, match="baselines entries"):
        bad_baseline = _valid_raw()
        bad_baseline["options"]["metrics"]["baselines"] = ["random_baseline"]  # type: ignore[index]
        BioProfileGradingConfig.from_mapping(bad_baseline)

    # Regression test for F17: partial baseline subsets are rejected, and
    # reversed baseline order normalizes to the canonical pair and digest.
    for subset in (["cell_mean"], ["train_mean"]):
        partial = _valid_raw()
        partial["options"]["metrics"]["baselines"] = subset  # type: ignore[index]
        with pytest.raises(ValueError, match="must include both"):
            BioProfileGradingConfig.from_mapping(partial)

    reordered = _valid_raw()
    reordered["options"]["metrics"]["baselines"] = ["train_mean", "cell_mean"]  # type: ignore[index]
    reordered_cfg = BioProfileGradingConfig.from_mapping(reordered)
    assert reordered_cfg.metrics.baselines == ("cell_mean", "train_mean")
    assert reordered_cfg.digest == BioProfileGradingConfig.from_mapping(_valid_raw()).digest


def test_profile_metrics_are_registered_in_metric_registry() -> None:
    load_builtin_metrics()
    expected = {
        "profile_delta_pearson",
        "profile_all_gene_pearson",
        "profile_mae",
        "profile_pds",
        "profile_des",
        "profile_delta_mean",
    }
    registered = set(MetricRegistry.list())
    assert expected.issubset(registered)

    score = SimpleNamespace(
        predicted={
            "p_delta_top20": 0.65,
            "all_gene_pearson": 0.98,
            "mae": 0.02,
            "pds": 0.82,
            "des": None,
            "des_status": "deferred",
        },
        metadata={
            "improvements_over_baselines": {
                "cell_mean": {
                    "p_delta_top20": None,
                    "all_gene_pearson": 1.0,
                    "mae": 20.0,
                    "pds": 64.0,
                    "des": None,
                },
                "train_mean": {
                    "p_delta_top20": 25.0,
                    "all_gene_pearson": 0.5,
                    "mae": 10.0,
                    "pds": 64.0,
                    "des": None,
                },
            }
        },
    )
    delta_r = MetricRegistry.get("profile_delta_pearson")().measure(None, None, score)
    assert delta_r.value == pytest.approx(0.65)

    all_p = MetricRegistry.get("profile_all_gene_pearson")().measure(None, None, score)
    assert all_p.value == pytest.approx(0.98)
    assert all_p.metadata["contrast_only"] is True

    pds_res = MetricRegistry.get("profile_pds")().measure(None, None, score)
    assert pds_res.value == pytest.approx(0.82)

    des_res = MetricRegistry.get("profile_des")().measure(None, None, score)
    assert des_res.value is None
    assert des_res.metadata["status"] == "deferred"

    delta_mean = MetricRegistry.get("profile_delta_mean")()
    delta_mean.setup({"baseline": "train_mean", "metric": "p_delta_top20"})
    assert delta_mean.measure(None, None, score).value == pytest.approx(25.0)

    delta_mean_cm = MetricRegistry.get("profile_delta_mean")()
    delta_mean_cm.setup({"baseline": "cell_mean", "metric": "p_delta_top20"})
    assert delta_mean_cm.measure(None, None, score).value is None

    # Unknown config keys (e.g. typo 'basline') must raise ValueError rather than
    # silently falling back to train_mean.
    with pytest.raises(ValueError, match="unknown keys"):
        MetricRegistry.get("profile_delta_mean")().setup({"basline": "cell_mean"})

    # Enabled DES with missing value must fail closed rather than reporting deferred.
    broken_des = SimpleNamespace(
        predicted={
            "p_delta_top20": 0.5,
            "all_gene_pearson": 0.9,
            "mae": 0.1,
            "pds": 0.7,
            "des": None,
            "des_status": "enabled",
        },
        metadata={},
    )
    with pytest.raises(ValueError, match="missing while des_status='enabled'"):
        MetricRegistry.get("profile_des")().measure(None, None, broken_des)


def test_load_builtin_metrics_does_not_require_numpy_or_scipy(monkeypatch) -> None:
    """Global metric registration must succeed in base installs without [bio] extras."""
    for mod_name in (
        "alphadiana.scorer.bio.profile_registry",
        "alphadiana.scorer.bio.profile_config",
        "alphadiana.scorer.bio.profile_metrics",
    ):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)
    for blocked in ("numpy", "scipy", "scipy.stats"):
        monkeypatch.setitem(sys.modules, blocked, None)

    load_builtin_metrics()
    metric = MetricRegistry.get("profile_delta_mean")()
    metric.setup({"baseline": "train_mean", "metric": "pds"})
    assert "alphadiana.scorer.bio.profile_metrics" not in sys.modules
