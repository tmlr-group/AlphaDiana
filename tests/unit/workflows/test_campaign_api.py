"""Campaign selection and file writes are provider operations, not parser policy."""

from dataclasses import replace

import pytest
import yaml

from alphadiana.workflows.campaign_api import materialize_runs, select_runs
from alphadiana.workflows.rollout_campaign import ConcreteRun, ModelSpec, PathTemplate


def test_campaign_orders_filters_and_materializes_exact_commands(tmp_path):
    manifest = tmp_path / "campaign.yaml"
    manifest.write_text(yaml.safe_dump({
        "campaign_id": "fixture",
        "models": [{"id": "model", "model_name": "model", "api_base_env": "MODEL_URL",
            "api_key_env": "MODEL_KEY", "official_model_name": "model"}],
        "path_templates": [
            {"id": "late", "benchmark": "custom", "harness": "direct_llm", "backend": "alphadiana",
             "max_concurrent": 1, "base_wave": "wave_c_high_risk", "base_risk": "high_risk",
             "config_path": "fixture.yaml"},
            {"id": "early", "benchmark": "custom", "harness": "direct_llm", "backend": "alphadiana",
             "max_concurrent": 1, "base_wave": "wave_a_mainline", "base_risk": "mainline",
             "config_path": "fixture.yaml"},
        ],
    }))
    runs = select_runs(manifest)
    assert [run.path.id for run in runs] == ["early", "late"]
    assert len({run.run_id for run in runs}) == 2
    all_paths = materialize_runs(runs, output_dir=tmp_path / "all-scripts", kind="both")
    assert len(set(all_paths)) == 4
    assert all(path.exists() for path in all_paths)
    assert [run.path.id for run in select_runs(manifest, wave="wave_c_high_risk")] == ["late"]
    assert select_runs(manifest, model="missing") == []
    paths = materialize_runs(runs[:1], output_dir=tmp_path / "scripts", kind="both")
    assert len(paths) == 2
    for path in paths:
        body = path.read_text()
        assert body.startswith("#!/usr/bin/env bash\nset -euo pipefail\n")
        assert "# run_id: " + runs[0].run_id in body
        assert path.stat().st_mode & 0o777 == 0o755
    previous = [path.read_bytes() for path in paths]
    assert materialize_runs(runs[:1], output_dir=tmp_path / "scripts", kind="both") == paths
    assert [path.read_bytes() for path in paths] == previous


def test_empty_selection_does_not_create_output(tmp_path):
    output = tmp_path / "scripts"
    assert materialize_runs([], output_dir=output) == []
    assert not output.exists()
    with pytest.raises(ValueError, match="kind must"):
        materialize_runs([], output_dir=output, kind="invalid")


def test_campaign_rejects_repeated_identical_templates(tmp_path):
    manifest = tmp_path / "campaign.yaml"
    template = {
        "id": "first",
        "benchmark": "custom",
        "harness": "direct_llm",
        "backend": "alphadiana",
        "max_concurrent": 1,
        "base_wave": "wave_a_mainline",
        "base_risk": "mainline",
    }
    model = {
        "id": "model",
        "model_name": "model",
        "api_base_env": "MODEL_URL",
        "api_key_env": "MODEL_KEY",
        "official_model_name": "model",
    }
    manifest.write_text(yaml.safe_dump({
        "campaign_id": "fixture",
        "models": [model],
        "path_templates": [template, template],
    }))

    with pytest.raises(ValueError, match="Duplicate campaign run ID: fixture_custom_direct_llm_model"):
        select_runs(manifest)


@pytest.mark.parametrize("duplicate_id", ["shared", "SHARED"])
def test_materialize_rejects_duplicate_run_ids_before_writing(tmp_path, duplicate_id):
    model = ModelSpec("model", "model", "MODEL_URL", "MODEL_KEY", "model", False)
    template = PathTemplate(
        "path", "custom", "direct_llm", "alphadiana", 1, "wave", "risk", (), "fixture.yaml"
    )
    run = ConcreteRun("fixture", "shared", model, template, "wave", "risk", (), {})
    duplicate = replace(run, run_id=duplicate_id, overrides={"temperature": 0.2})
    output = tmp_path / "scripts"

    with pytest.raises(ValueError, match=f"Duplicate campaign run ID: {duplicate_id}"):
        materialize_runs([run, duplicate], output_dir=output, kind="both")
    assert not output.exists()
