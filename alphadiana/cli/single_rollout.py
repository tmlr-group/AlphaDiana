"""Compatibility single-rollout API and Core command entrypoint."""
from alphadiana._cli_compat import cli_module
from alphadiana.workflows.single_rollout import (
    run_single, _SingleTaskBenchmark, _select_task, _record_payload,
)


def main(argv=None):
    return cli_module("single_rollout").main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
