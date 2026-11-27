# Harbor verifier snapshots and replay

Harbor owns the Terminus2 execution and official verifier lifecycle. With
`retain_verifier_snapshot: true`, Diana captures the task container at the
verification-started hook, after solver execution and before verifier effects.
An independent replay must use that snapshot and the original verifier inputs.
See [TB2](../benchmarks/terminal-bench-2.md#native-terminus2-through-runner-and-the-python-api)
and [saved-run rescoring](../getting-started/python-api.md#reopen-and-rescore).

## Prerequisites

Install the candidate Diana/Core wheels and test dependencies in a fresh
environment. Install the Harbor version required by the selected executor in a
compatible interpreter. For example, Harbor 0.13.1 requires Python >=3.12;
Diana's Python >=3.10 base requirement does not change Harbor's requirement.
Use Docker with Compose and an immutable local Linux fixture image containing
Python, Bash, coreutils and tar. Preserve its exact image identity.

## Exercise the snapshot boundary

Set `ALPHADIANA_HARBOR_PYTHON` to the absolute Harbor interpreter and
`ALPHADIANA_HARBOR_TEST_IMAGE` to the immutable fixture image identity. From
the candidate checkout, run:

```sh
python -m pytest -q -ra \
  tests/integration/test_verifier_replay.py::test_native_harbor_hook_captures_pre_verifier_state
```

The real Harbor oracle creates `/solver-marker`. The verification-started hook
captures the container before the verifier creates `/verifier-marker`. The
restored image must contain the first marker and exclude the second. Both the
original Harbor verifier and Diana's independent replay must return reward 1.
A skip is an unmet prerequisite, not a successful boundary check.

For installed-package qualification, copy only this test file outside the
checkout. Run the environment's `python -I -m pytest -o pythonpath=` there;
remove source `PYTHONPATH` and record module origins. Retain the image, Harbor,
Core/Diana wheel identities and cleanup observations. Remove only the owned
trial/replay containers and snapshot; preserve pre-existing images.

This constructed, model-free Docker fixture does not qualify official TB2
tasks, an external solver, Pi-Harbor, rootless Podman or GPU performance.
Recorded Diana 0.1.1 results remain historical evidence in the dev archive.
