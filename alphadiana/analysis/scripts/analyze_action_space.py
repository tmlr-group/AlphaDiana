"""Compatibility entrypoint for Core's offline analysis command."""
from alphadiana._cli_compat import cli_module


def _build_parser():
    return cli_module("analysis_action_space")._build_parser()


def main(argv=None):
    return cli_module("analysis_action_space").main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
