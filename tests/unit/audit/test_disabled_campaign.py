"""Opting out preserves campaign identity and excludes unused audit credentials."""

import copy
import json

import pytest

from alphadiana.workflows.campaign import CampaignPlan, plan_campaign
from tests.unit.workflows.test_versioned_campaign import manifest


def test_disabled_audit_preserves_frozen_campaign_identity(tmp_path):
    original = manifest(tmp_path)
    baseline = plan_campaign(original)
    explicit = copy.deepcopy(original)
    explicit["defaults"]["audit"] = {
        "enabled": False,
        "max_model_calls": 72,
        "agent_config": {"api_key": "unused-audit-secret"},
    }
    disabled = plan_campaign(explicit)
    assert baseline.summary() == disabled.summary()
    frozen = tmp_path / "frozen.json"
    disabled.save(frozen)
    text = frozen.read_text()
    assert "unused-audit-secret" not in text
    assert '"audit"' not in text
    restored = CampaignPlan.load(frozen)
    assert restored.summary() == baseline.summary()
    assert all(not run.configuration().audit.enabled for run in restored.runs)
    assert json.loads(text)


def test_enabled_audit_refuses_frozen_campaign_before_writing(tmp_path):
    from tests.unit.audit.test_stage import CONFIG

    raw = manifest(tmp_path)
    raw["defaults"]["audit"] = {"enabled": True, "agent_config": dict(CONFIG)}
    with pytest.raises(
        ValueError, match="Auditor runs are not supported by frozen campaigns"
    ):
        plan_campaign(raw)
    assert not (tmp_path / "results").exists()
