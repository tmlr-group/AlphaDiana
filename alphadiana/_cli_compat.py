"""Load the optional Core interaction app for historical Diana entrypoints."""
from importlib import import_module


def cli_module(name: str):
    try:
        return import_module(f"alphacore_cli.evaluation.{name}")
    except ModuleNotFoundError as error:
        if error.name == "click" or str(error.name).startswith("alphacore_cli"):
            raise RuntimeError(
                "This command requires the Core CLI evaluation app. Install "
                "AlphaDiana with its 'cli' extra and the validated alphacore-cli wheel."
            ) from error
        raise
