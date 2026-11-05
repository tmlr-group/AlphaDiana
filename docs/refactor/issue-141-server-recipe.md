# Issue 141: bounded installed Linux endpoint recipe

Current execution results: [Linux acceptance checkpoint, 2026-11-05](server-acceptance-20261105.md).

This recipe is a test-only external adapter and evaluator fixture. It uses the
public workflow and evaluation-service APIs from independently installed
Diana/Core wheels. It does not start, configure, reserve, or qualify a model
server. It does not import Apollo/Hebe or add a source checkout to `PYTHONPATH`.
The caller must first admit the source/artifact combination, Linux dependencies,
model identity/revision/quantization, exact runtime stack and resource budget.

## Seven Linux isolation contracts

Copy the exact committed `tests/engine/test_linux_sandbox.py` into a test-only
closure, and record its revision and SHA-256. The required selectors are:

- `test_python_science_and_private_authority_canaries`
- `test_node_threads_work_but_processes_network_and_host_reads_do_not`
- `test_sandbox_identity_is_stable_across_independent_builds`
- `test_broad_software_grant_is_rejected`
- `test_missing_linux_prerequisite_fails_closed`
- `test_ignored_constructor_never_imports_candidate`
- `test_explicit_conda_runtime_preserves_science_and_site_aliases`

The last case reads `ALPHADIANA_TEST_CONDA_PYTHON` and otherwise skips. Its runtime
constructor technically accepts an explicit venv interpreter too; the test does
not inspect Conda metadata. However, supplying the same ordinary venv would only
recheck that layout, not qualify the separate Conda-layout claim selected by the
issue. Record the actual interpreter layout honestly. Do not invent a mandatory
Conda dependency for the production runner or relabel an ordinary venv as Conda.

With the admitted installed-wheel interpreter, explicit Node and selected Conda
interpreter, run from the isolated test closure:

```sh
ALPHADIANA_LINUX_INTEGRATION=1 \
ALPHADIANA_TEST_NODE="$NODE" \
ALPHADIANA_TEST_CONDA_PYTHON="$CONDA_PYTHON" \
"$DIANA_PYTHON" -I -c '
import pathlib,sys,alphadiana,alphacore
for module in (alphadiana,alphacore):
    assert pathlib.Path(module.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix).resolve())
import pytest
raise SystemExit(pytest.main(["-q","-ra","-p","no:cacheprovider","--import-mode=importlib",
"--junitxml="+sys.argv[1],"tests/engine/test_linux_sandbox.py"]))
' "$EVIDENCE/diana-linux7.xml"
```

Require seven passes and zero errors/failures/skips. Bubblewrap, compiler/-ldl,
libseccomp, user/mount/PID namespaces, psutil, NumPy and SciPy are prerequisites.
A package import or namespace setting alone is not a successful isolation probe.

## Direct/service equivalence with a real endpoint

Copy `scripts/validation/validate_server_endpoint.py` as the exact test-only
recipe; record its hash. This file declares and registers its external adapter
in each cold child, instead of relying on a parent process's registry state.
The installed environment must contain Diana/Core and ordinary dependencies,
including the service's Pydantic dependency, with Apollo and Hebe absent.
The script verifies installed locations, rejects editable distributions, and
hashes provider package members before and after each child. The coordinator
must independently verify the wheels and their manifest before installation.

Use a new private evidence directory and an absolute JSON profile:

```json
{
  "api_base": "http://127.0.0.1:19641/v1",
  "model": "EXACT_ADMITTED_SERVED_MODEL_ID",
  "evidence_kind": "actual-model",
  "runtime_record": "/absolute/path/to/admitted-runtime.json"
}
```

The runtime record must include top-level `api_base` and `model` strings exactly
matching the profile. The actual-model port must be explicitly admitted as 19641
or 19642; the script never chooses another port automatically. Selecting 19642
requires its own independent admission, not permission to bypass an occupied
19641 listener. The runtime record must also contain the admitted source/wheel, model,
GPU UUID, serving engine/version, tokenizer/template/parser and launch-budget
identities. The recipe records its hash; it does not treat the existence of JSON
as GPU/model approval. If the endpoint requires a key, set the explicit
`DIANA_ACCEPTANCE_API_KEY` environment variable. No key is discovered from other
users' files or included in the profile/receipt. The endpoint must remain
loopback-bound; an occupied port blocks the run.

```sh
env -u PYTHONPATH -u PYTHONHOME PYTHONNOUSERSITE=1 \
  "$DIANA_PYTHON" -I "$RECIPE" compare "$PROFILE" "$NEW_EVIDENCE"
```

The command starts two cold Python evaluation children serially: direct workflow
and service. Each makes exactly one intended HTTP generation, then rereads/resumes
the committed result with zero additional requests. Both use one synthetic
addition fixture, one rollout, no task or transport retries, seed 0, temperature
0, 512 output-token maximum, and explicit `enable_thinking: false`. The service
request explicitly sets `task_retries=0`; existing clients retain their historical
one-retry default and generated run IDs.

Each HTTP worker has a 180-second wall deadline and stays in its parent's owned
process group. The enclosing child has a 240-second deadline and bounded Core
cleanup. The response is limited to 8 MiB. The fixture answer and a private
metadata canary are retained on the evaluator side, and the adapter refuses
unprojected protected fields. The actual independent numeric scorer must report
`valid_scored`, `correct=true`, and `score=1`; a scored wrong answer fails. The
normalized direct/service result must agree on task, sample, answer, validity
and score. Analyzer evidence and immutable result hashes are retained.

`protocol-fixture` profiles permit an explicitly selected temporary loopback
port for constructed HTTP tests. Their receipts remain labeled protocol fixtures
and cannot establish real-model or GPU acceptance. One failed attempt is retained;
there is no stochastic retry loop. Preserve the entire output tree after failure.

## Remaining issue scope

This recipe qualifies only success, protected input projection, explicit child
loading, direct/service result equivalence and durable resume. It does not qualify
actual server-backed cancellation, verifier-error/partial-write/contention fault
injection, Pi/Podman execution, native token/logprob capture, Apollo/Hebe handoff,
or CUDA training. Existing deterministic contract tests support those boundaries
but do not replace their selected Linux/model execution. Native capture must use
the public capture API with real endpoint token IDs/logprobs and exact policy,
model and tokenizer attestations; never reconstruct or fabricate them from text.
Keep issue 141 and its parent open until their complete acceptance is satisfied.
