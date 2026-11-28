"""Core presentation retains every published data-preparation entrypoint."""

from importlib import import_module

import pytest

from alphadiana.data_preprocess.command_api import (
    PREPARATION_API_VERSION, available_builders, get_builder,
)


BUILDER_OWNERS = {
    "prepare_aime": "math.aime",
    "prepare_deep_research": "deepresearch.deep_research_bench",
    "prepare_deep_research_datasets": "deepresearch.deep_research_datasets",
    "prepare_deep_search": "deepresearch.deep_search",
}


@pytest.mark.parametrize("name", [name for name in available_builders() if name != "math.prepare"])
def test_builder_help_uses_canonical_catalog_and_keeps_exit_status(name, capsys):
    provider = get_builder(name)
    assert provider.__name__ == "alphadiana.data_preprocess." + BUILDER_OWNERS.get(name, name)
    command = import_module("alphacore_cli.evaluation.data_" + name.replace(".", "_"))
    with pytest.raises(SystemExit) as result:
        command.main(["--help"])
    assert result.value.code == 0
    assert "usage:" in capsys.readouterr().out


def test_catalog_rejects_unknown_module_instead_of_importing_it():
    assert PREPARATION_API_VERSION == 1
    with pytest.raises(ValueError, match="Unknown dataset builder"):
        get_builder("os")


def test_legacy_math_recipe_keeps_explicit_migration_status(capsys):
    assert import_module("alphacore_cli.evaluation.data_math_legacy").main([]) == 2
    assert "alphaapollo.workflows.prepare_math" in capsys.readouterr().err
