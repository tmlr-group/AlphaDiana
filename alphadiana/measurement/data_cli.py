"""Compatibility measurement data command and historical record-reader alias."""
from alphadiana._cli_compat import cli_module
from .commands import read_solver_records as _read_solver_records


def main(argv=None):
    return cli_module("measurement_data").main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
