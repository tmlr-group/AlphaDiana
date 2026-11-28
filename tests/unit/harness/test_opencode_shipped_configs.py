"""Every shipped OpenCode recipe and campaign variant passes the OpenCode contract."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from alphadiana.command_api import load_config
from alphadiana.harness.opencode import validate_config
from alphadiana.workflows.campaign import plan_campaign

CONFIGS = Path(__file__).resolve().parents[3] / "configs"
_ENV = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)")


def _shipped_opencode(kind):
    for path in sorted(CONFIGS.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        if kind == "campaign":
            agent = (data.get("defaults") or {}).get("agent") if "variants" in data else None
        elif {"benchmark", "data"} & set(data):
            agent = data.get("agent")
        else:
            continue
        if isinstance(agent, dict) and agent.get("name") == "opencode":
            yield path


RECIPES = list(_shipped_opencode("recipe"))
CAMPAIGNS = list(_shipped_opencode("campaign"))


def _placeholder_env(path):
    env = {}
    for name in set(_ENV.findall(path.read_text(encoding="utf-8"))):
        if "URL" in name or "API_BASE" in name:
            env[name] = "http://127.0.0.1:9/v1"
        elif "IMAGE" in name:
            env[name] = "localhost/placeholder@sha256:" + "a" * 64
        else:
            env[name] = "placeholder"
    return env


def _relative(path):
    return str(path.relative_to(CONFIGS))


def test_shipped_opencode_configs_are_discovered():
    assert len(RECIPES) >= 20
    assert CAMPAIGNS


@pytest.mark.parametrize("path", RECIPES, ids=_relative)
def test_shipped_opencode_recipe_passes_opencode_validation(monkeypatch, path):
    for name, value in _placeholder_env(path).items():
        monkeypatch.setenv(name, value)
    validate_config(load_config(path).agent_config)


@pytest.mark.parametrize("path", CAMPAIGNS, ids=_relative)
def test_shipped_opencode_campaign_variants_pass_opencode_validation(
    monkeypatch, path
):
    for name, value in _placeholder_env(path).items():
        monkeypatch.setenv(name, value)
    runs = plan_campaign(path).runs
    assert runs
    for run in runs:
        validate_config(run.configuration().agent_config)


_VALIDATE = """
import json, sys
from alphadiana.command_api import load_config, validate_config
print(json.dumps(list(validate_config(load_config(sys.argv[1])).errors)))
"""


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("streaming", False, "streaming=false"),
        ("presence_penalty", 1.5, "presence_penalty"),
    ],
)
def test_alphadiana_validate_applies_opencode_contract(
    tmp_path, field, value, message
):
    # A fresh interpreter keeps the result independent of agent modules that
    # earlier tests may already have registered.
    source = CONFIGS / "examples" / "aime2026_opencode.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    data["agent"]["config"][field] = value
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(yaml.safe_dump(data), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-c", _VALIDATE, str(recipe)],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, **_placeholder_env(source)},
        check=True,
    )
    errors = json.loads(result.stdout.strip().splitlines()[-1])

    assert any(message in error for error in errors), errors
