from __future__ import annotations

import os
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from alphadiana.workflows.campaign_api import materialize_runs
from alphadiana.workflows.rollout_campaign import (
    ConcreteRun,
    ModelSpec,
    PathTemplate,
    _resolve_overrides_for_validation,
)


def _run(backend: str, overrides: dict) -> ConcreteRun:
    return ConcreteRun(
        "campaign",
        "test-run",
        ModelSpec("model", "model", "CAMPAIGN_BASE", "CAMPAIGN_KEY", "model", False),
        PathTemplate(
            "path", "benchmark", "harness", backend, 1, "wave", "risk", (), "model.yml"
        ),
        "wave\ntouch injected",
        "risk",
        (),
        overrides,
    )


@pytest.mark.parametrize(
    "backend", ["alphadiana", "official_swebench_verified", "official_terminal_bench_2"]
)
def test_generated_campaign_scripts_preserve_literal_arguments(
    tmp_path: Path, backend: str
):
    tool = tmp_path / "tools"
    tool.mkdir()
    capture = '#!/bin/bash\nprintf "%s\\n" "$@"\n'
    for name in ("python", "harbor"):
        path = tool / name
        path.write_text(capture)
        path.chmod(0o755)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/activate.sh").touch()
    checkout = tmp_path / "official checkout"
    (checkout / "SWE-agent").mkdir(parents=True)
    (checkout / ".venv/bin").mkdir(parents=True)
    for name in ("sweagent", "python"):
        path = checkout / ".venv/bin" / name
        path.write_text(capture)
        path.chmod(0o755)
    injection = "$(touch injected)"
    env = {
        **os.environ,
        "PATH": f"{tool}{os.pathsep}{os.environ['PATH']}",
        "DIRECTLLM_SWE_VERIFIED_ROOT": str(checkout),
        "DIRECTLLM_TB2_ROOT": str(checkout),
        "CAMPAIGN_BASE": "local route with spaces",
        "CAMPAIGN_KEY": "local key with spaces",
    }
    run = _run(
        backend,
        {injection: injection, "url": "$CAMPAIGN_BASE", "temperature": injection},
    )
    (path,) = materialize_runs([run], output_dir=tmp_path / "scripts")
    result = subprocess.run(
        ["/bin/bash", str(path)],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    artifacts = list(tmp_path.rglob("injected"))
    assert artifacts == []
    assert any("local route with spaces" in arg for arg in result.stdout.splitlines())
    if backend != "official_terminal_bench_2":
        assert injection in result.stdout


def test_invalid_campaign_names_and_complex_variable_references(monkeypatch):
    run = _run("alphadiana", {})
    for bad in ("../escape", "bad/run", "bad\nname"):
        with pytest.raises(ValueError, match="identifier"):
            replace(run, run_id=bad)
    with pytest.raises(ValueError, match="variable name"):
        replace(run.model, api_base_env="BASE; touch injected")
    monkeypatch.setenv("CAMPAIGN_BASE", "expected")
    assert _resolve_overrides_for_validation(
        {"url": "$CAMPAIGN_BASE", "name": "$(touch injected)"}
    ) == {"url": "expected", "name": "$(touch injected)"}
