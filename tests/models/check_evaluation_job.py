"""Check the job model and require a counterexample for early lease release."""

import argparse
import subprocess
from pathlib import Path


def run_model(jar: Path, config: str, output: Path) -> subprocess.CompletedProcess:
    """Run TLC with the selected configuration and retain the state trace."""
    model = Path(__file__).resolve().parent
    command = [
        "java",
        "-XX:+UseParallelGC",
        "-cp",
        str(jar.resolve()),
        "tlc2.TLC",
        "-workers",
        "1",
        "-metadir",
        str(output / config),
        "-config",
        config,
        "evaluation_job.tla",
    ]
    result = subprocess.run(
        command,
        cwd=model,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=90,
    )
    (output / f"{config}.log").write_text(result.stdout, encoding="utf-8")
    return result


def main() -> None:
    """Require a passing model and the intended failing model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tlc-jar", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True)
    good = run_model(args.tlc_jar, "evaluation_job.cfg", args.output)
    if (
        good.returncode
        or "Model checking completed. No error has been found" not in good.stdout
    ):
        raise SystemExit(
            "TLC did not complete the job model. See evaluation_job.cfg.log."
        )
    bad = run_model(args.tlc_jar, "early_release.cfg", args.output)
    if (
        not bad.returncode
        or "Invariant WorkersRetainLease is violated" not in bad.stdout
    ):
        raise SystemExit(
            "TLC did not detect early lease release. See early_release.cfg.log."
        )
    print(f"TLC passed the job model and rejected early release. Logs: {args.output}")


if __name__ == "__main__":
    main()
