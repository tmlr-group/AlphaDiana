"""Audit opt-in must be consumed and invalid budgets refused before execution."""

import pytest

from alphadiana.workflows.config.experiment_config import ExperimentConfig


def test_yaml_audit_opt_in_is_retained(tmp_path):
    path = tmp_path / "run.yaml"
    path.write_text(
        'agent: {name: pi}\nbenchmark: {name: skysynth_kvstore}\nscorer: {name: skysynth_kvstore}\naudit:\n  enabled: true\n  max_model_calls: 24\n  agent_config: {image: "sha256:'
        + "a" * 64
        + '", model: test, api_base: "http://localhost/v1"}\n'
    )
    config = ExperimentConfig.from_yaml(str(path))
    assert config.audit.enabled
    assert config.audit.max_model_calls == 24
    assert config.audit.agent_config["model"] == "test"


def test_omitted_audit_is_disabled():
    config = ExperimentConfig("pi", "", "custom", "numeric")
    assert config.audit.enabled is False


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": "false"},
        {"enabled": True, "max_model_calls": 0},
        {"enabled": True, "probe_timeout_sec": -1},
        {"enabled": True, "probe_sessions": 0},
        {"enabled": True, "reaudit_reserve_calls": -1},
        {"enabled": True, "max_compile_fixes": -1},
        {"enabled": True, "max_model_calls": 4},
        {"enabled": True, "max_model_calls": 10, "reaudit_reserve_calls": 4},
        {"enabled": True, "max_repair_rounds": True},
        {"enabled": True, "total_time_sec": float("nan")},
        {"enabled": True, "unknown": 1},
        {"enabled": True, "agent_name": "direct_llm"},
    ],
)
def test_invalid_audit_config_rejected_at_configuration_boundary(bad):
    with pytest.raises(ValueError):
        ExperimentConfig("pi", "", "custom", "numeric", audit=bad)
