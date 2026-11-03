"""Historical CLI namespace; importing domain adapters does not load the UI app."""

__all__ = ["main"]


def __getattr__(name):
    if name != "main":
        raise AttributeError(name)
    from alphadiana._cli_compat import cli_module

    return cli_module("commands").main
