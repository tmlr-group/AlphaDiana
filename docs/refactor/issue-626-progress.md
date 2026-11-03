# Issue 626 execution evidence

This log covers AlphaDiana's part of the four-repository refactor. Commands use
an isolated Python 3.12 environment and the shared heavy-check lock. Full logs,
dependency freezes, source identities, and command results are retained in the
workspace's `.refactor/evidence/diana/`; they are not published because they
contain machine-specific paths.

## P0: merged-source baseline

Baseline source: `64e1ff754ed98e3319ec4bf6c29b2d96bcf7753c`, clean checkout.
Installed extras: `analysis,evox-native,dashboard`; test tools: `pytest,build`.
`uv pip check` passed. The resolved dependency freeze is
`baseline-requirements.txt` in the private evidence directory.

| Check | Result | Evidence directory |
| --- | --- | --- |
| Full tests inside the coding tool sandbox | 1054 passed, 83 failed, 81 skipped, 7 errors | `20261103T154542882255Z-baseline-pytest` |
| Same full tests with host process permissions | 1139 passed, 5 failed, 81 skipped | `20261103T154816023038Z-baseline-pytest-host` |

The first run could not bind local fixture servers, query process state, create
the temporary home-directory canaries, or launch nested macOS Seatbelt tests.
The host run removed those environmental failures without changing source or
weakening the candidate sandbox.

The five remaining failures asserted the fixed context-window headroom removed
by accepted product commit `48153fcd41536aebde3bbeba7d8d23497a8d0987`.
The tests now retain positive-integer validation and Pi-only configuration
boundaries, while accepting positive windows without a fixed output reservation
precheck. Product behavior is unchanged.

Focused regression: `python -m pytest -q tests/harness/test_native_harnesses.py
tests/harness/test_pi_context_window.py` passed 54 tests, with one installed-Pi
check skipped (`20261103T155313919634Z-p0-pi-contracts`).

Skipped checks remain unverified: Linux-specific sandboxing, pinned container
images, installed native Pi, optional Torch/NetworkX, and Node-dependent tests
when Node was absent from the baseline PATH. Subsequent stage evidence records
any expanded coverage separately; a skip never means that capability passed.
