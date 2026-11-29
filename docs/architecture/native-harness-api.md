# Native harness runtime API

AlphaDiana exposes `alphadiana.harness.native` for consumers that configure
or supervise its Pi and DeepSeek harnesses. Consumers check
`NATIVE_HARNESS_API_VERSION == 1` before calling this port. Importing it performs
no runtime discovery, process startup or optional dependency import.

This is a public boundary over the existing implementation, not a second
runtime. Existing internal paths remain available for Diana's own callers.
There are no changes to configuration defaults, candidate digests, cleanup
leases, exception propagation or scoring protocols.

| Operation | Existing contract |
| --- | --- |
| `validate_config(config, *, harness="pi")` | Validate the existing native harness fields, immutable image selection, candidate identity and harness-specific options. Process mode retains its platform and path checks. This does not start a container or process. |
| `validate_process_settings(config, executable_key)` | Validate one installed native executable and its owned private process root. Requires the `native-process` extra. Darwin requires a successful kernel-label ownership capability probe; unavailable or nested sandbox ownership remains an error. |
| `relative_file(value)` | Validate and normalize the existing relative POSIX candidate file path. Absolute paths, dot traversal and backslashes remain errors. |
| `tree_digest(root)` | Hash sorted relative paths, executable modes and content using the existing candidate format. Symlinks and special files remain errors. The caller owns the source tree and its lifetime. |
| `remove_container(runtime, container)` | Stop/remove one container already owned by the caller, retaining the existing bounded retries, timeouts and `PodmanError` failures. The function does not infer ownership from the name. |
| `cleanup_podman_execution(execution_id, runtime=None)` | Select only the exact `alphadiana.execution` label and apply the existing container removal. An optional caller-supplied `PodmanCLI` retains the existing dependency-injection contract. |
| `cleanup_process_execution(execution_id, process_root)` | Use the existing private directory, PID/creation identity and execution-marker checks. Missing lease directories remain a no-op; malformed leases fail before any recorded process is killed. |

Both execution cleanup functions require the existing 32-character lowercase
hex execution identifier. Process cleanup is a recovery operation for owned
leases, not permission to launch the unsupported Darwin process profile. It
does not turn trusted-process markers into a security boundary. Container
cleanup likewise does not grant broader filesystem or network isolation.

Hebe owns candidate selection, training configuration, publication and job
leases; it can call these operations through the installed Diana package.
Neither a nested checkout nor imports from `alphadiana.harness._internal` are
part of this public contract. The package version identifies availability of
the port, while the approved artifact digest identifies the exact executable
implementation. Use the same release combination and checksum manifest for
installation and private-worker verification. The [independent package
installation profiles](../getting-started/installation.md#install-the-package) explain the base API,
optional first-party adapters and shared combination procedure.

`tests/unit/harness/test_native_api.py` covers import independence, real candidate
files and modes, validation failures, container cleanup protocol calls and
owned process lease behavior. The actual Podman/platform integration suites
remain separate qualification gates; an injected runtime test is not evidence
of an installed rootless Podman service.

## Packaged integration fixture

`alphadiana.testing.native_model_fixture.model_server` supplies the existing
deterministic OpenAI-compatible test service. It remains an explicit context
manager: import starts no service, and exit shuts down its loopback HTTP server
and joins its serving thread. Its returned endpoint uses
`host.containers.internal` for the native container caller; host-side tests
connect to the same port at `127.0.0.1`.

Use `python -m alphadiana.testing.native_model_fixture --port 8765` to run the
same fixture manually. The source entry
`scripts/validation/native_model_fixture.py` delegates to that packaged module.
Callers must not derive a source-tree `scripts/` path from an installed package.
The fixture's constructed token IDs, answers and tools test transport and
capture contracts; they are not model-quality or optimizer evidence.
