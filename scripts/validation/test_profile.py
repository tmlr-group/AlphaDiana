"""Select a reproducible test scope and diagnose its optional prerequisites."""

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILES = {
    "text": (
        ("pytest", "alphadiana", "alphacore_cli", "click", "matplotlib", "scipy"),
        "Install the documented Core/CLI source siblings and .[cli,analysis,benchmarks,agents].",
    ),
    "bio": (
        ("pytest", "alphadiana_bio"),
        "Install the same checkout's ./extensions/bio distribution.",
    ),
    "robotics": (
        ("pytest", "alphadiana_robotics"),
        "Install the same checkout's ./extensions/robotics distribution.",
    ),
    "milo": (
        ("pytest", "alphadiana_bio", "numpy", "pandas", "anndata", "scipy", "numba"),
        "Install ./extensions/bio[bio-statistics,bio-milo-groups,bio-milo-plots].",
    ),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    args, pytest_args = parser.parse_known_args(argv)
    modules, instruction = PROFILES[args.profile]
    missing = [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        print(
            f"Profile {args.profile} prerequisites missing: {', '.join(missing)}. "
            f"{instruction}",
            file=sys.stderr,
        )
        return 2
    if args.profile == "text":
        paths = [
            line.strip()
            for line in (ROOT / "tests/profiles/text.txt").read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
    elif args.profile == "bio":
        paths = ["tests/unit/scorer/bio"]
    elif args.profile == "robotics":
        paths = [
            "tests/unit/scorer/test_robotics_registration.py",
            "tests/unit/results/test_robotics_inspection.py",
        ]
    else:
        paths = [
            "tests/unit/analysis/test_milo_abundance.py",
            "tests/unit/analysis/test_milo_groups.py",
            "tests/unit/analysis/test_milo_visualization.py",
        ]
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]
    return subprocess.call(
        [sys.executable, "-m", "pytest", *paths, *pytest_args], cwd=ROOT
    )


if __name__ == "__main__":
    raise SystemExit(main())
