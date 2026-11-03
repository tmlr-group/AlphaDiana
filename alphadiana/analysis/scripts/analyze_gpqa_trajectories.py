"""Compatibility entrypoint for Core's offline analysis command."""
from alphadiana._cli_compat import cli_module
from alphadiana.analysis.commands.gpqa_trajectories import _load_measurement_summary


def _build_parser():
    return cli_module("analysis_gpqa_trajectories")._build_parser()


def main(argv=None):
    return cli_module("analysis_gpqa_trajectories").main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
