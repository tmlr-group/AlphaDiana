"""Harbor artifact identities use the installed Core hashing implementation."""

import hashlib
from importlib.metadata import version

from alphacore.hashing import file_sha256
from alphacore.identity import component_identity
from alphadiana.harness.pi import harbor_results


def test_artifact_identity_uses_core_and_preserves_wire_fields(tmp_path):
    artifact = tmp_path / "trace.jsonl"
    content = b"x" * (1024 * 1024 + 31)
    artifact.write_bytes(content)
    assert harbor_results.file_sha256 is file_sha256
    assert harbor_results._artifact_entry(artifact) == {
        "path": str(artifact.resolve()),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "access": "read_only_post_run",
    }
    identity = component_identity()
    assert identity["version"] == version("alphacore")
    assert identity["package_sha256"]
