"""Core presentation retains every published data-preparation entrypoint."""

import pytest

from alphadiana.data_preprocess.command_api import (
    PREPARATION_API_VERSION, available_builders, get_builder,
)


@pytest.mark.parametrize("name", available_builders())
def test_builder_help_uses_canonical_catalog_and_keeps_exit_status(name, capsys):
    provider = get_builder(name)
    with pytest.raises(SystemExit) as result:
        provider.main(["--help"])
    assert result.value.code == 0
    assert "usage:" in capsys.readouterr().out


def test_catalog_rejects_unknown_module_instead_of_importing_it():
    assert PREPARATION_API_VERSION == 1
    with pytest.raises(ValueError, match="Unknown dataset builder"):
        get_builder("os")
