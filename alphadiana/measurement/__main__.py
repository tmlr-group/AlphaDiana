"""Compatibility command forwarding to the Core evaluation CLI."""
from alphadiana._cli_compat import cli_module


def main(argv=None):
    return cli_module('measurement_calibration').main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
