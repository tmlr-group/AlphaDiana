# Issue 139: native configuration, invocation and evidence

The shared Pi/DeepSeek adapter is now split into private responsibility owners:
`native_configuration` validates settings and candidate content,
`native_invocation` owns setup, dispatch and container cleanup, and
`native_evidence` preserves partial protocol evidence. `native_process` keeps
its existing process and lease protocol. This is a mechanical S5 increment;
native capture contracts and batch projection are a subsequent slice.

The old `harness._internal.podman_agent` module aliases the canonical invocation
module. Pi/DeepSeek select the canonical base class. Existing runtime lookup
patches for `PodmanCLI`, `run_bridge`, cleanup and partial response conversion
still reach actual invocation. Extracted configuration functions/constants and
the evidence converter remain the exact objects re-exported by that alias.
Configuration functions now use their canonical configuration globals.
The public native API remains version 1 with its existing lazy entry points.

All ten original top-level function/class bodies match their extracted source
text exactly against `19a567b892f9bf0e853913111b2348d1a5c33c8b`; constants are
unchanged and the two subject imports are the only caller changes. The proof
is `native-decomposition-static.json`, SHA-256
`8d67ec219d2901cbf4896f85f87b2a5296acc8141738bfe18763943630012a3d`.
The independent review is `native-decomposition-independent-review.json`,
SHA-256 `be3093144175af5bb81bf193d90d40fffaa64ed199b32e8131814a28ebaaf23f`.

Five new cases cover module/class and trusted legacy pickle identity, actual
solve with legacy runtime/evidence/cleanup patches, protected failure redaction,
and both cold import orders. Their focused source selection passed 132 tests,
with 23 tool/runtime skips and one process-cleanup deselection. The subsequent
host run included process cleanup and Pi/DeepSeek capture/HTTP contracts:
**215 passed, 33 skipped**, in 13.73 seconds, receipt
`20261104T132109575223Z-native-decomposition-host`. Source was unchanged.
The final staged whitespace check found one extra empty line at the end of
the new evidence module. Removing only that line left every function body
unchanged; `native-decomposition-final-whitespace.json` binds the exact old/new
bytes, and the five ownership cases passed again at
`20261104T132430053000Z-native-owner-final-whitespace`.

Those skips are retained explicitly: four cases need GNU timeout/bash, five
need a configured Pi executable, seven require Linux plus Pi, and seventeen
require the Linux native-process ownership profile. The first nine must be
revisited with available Mac prerequisites during S9; Linux-only cases remain
an applicable isolation gate rather than a Darwin pass. No real model,
simulator, server or GPU run is claimed here. Fresh installed qualification
and the remaining capture decomposition are still required.
