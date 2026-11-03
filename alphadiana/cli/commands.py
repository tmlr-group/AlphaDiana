"""Compatibility export of the Core evaluation command group."""
from alphadiana._cli_compat import cli_module

main = cli_module("commands").main

if __name__ == "__main__":
    main()
