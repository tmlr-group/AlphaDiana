"""Native inspection keeps exact source identity and confines artifact reads."""

import hashlib
import json
from contextlib import closing

import pytest
from alphacore.access import ROLE_SCOPES, AccessDenied, Principal

from alphadiana.results.review.contracts import digest
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.services.research import evidence as scoped_evidence
from alphadiana.services.research.service import ResearchService


def saved(root, *, files=None):
    root.mkdir(exist_ok=True)
    records = [
        {
            "task_id": "repeated-task",
            "attempt_id": str(i),
            "sample_index": 0,
            "problem": "Public input",
            "ground_truth": "PRIVATE-REFERENCE",
            "score": i,
            "correct": bool(i),
            "predicted": "old" if i == 0 else "new",
            "trajectory": [
                {
                    "role": "assistant",
                    "content": {
                        "text": f"turn-{i}",
                        "ground_truth": "PRIVATE-NESTED",
                        "api_key": "PRIVATE-KEY",
                    },
                }
            ],
            "artifact_manifest": {"files": files or {}},
        }
        for i in range(2)
    ]
    path = root / "saved.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in records))
    return path, [
        {"run_id": "saved", "line": i + 1, "sha256": digest(row)}
        for i, row in enumerate(records)
    ]


def test_exact_attempt_not_latest_and_public_projection(tmp_path):
    path, refs = saved(tmp_path)
    before = path.read_bytes()
    with closing(ResearchService(tmp_path)) as service:
        for i, expected in enumerate(["old", "new"]):
            graph = service.execute("workflow.graph", {"source": refs[i]})
            assert graph["source"] == refs[i]
            assert graph["identity"]["source_sha256"] == refs[i]["sha256"]
            assert (
                graph["identity"]["result_sha256"] == hashlib.sha256(before).hexdigest()
            )
            assert (
                next(n for n in graph["nodes"] if n["id"] == "output")["content"]
                == expected
            )
            assert all(n["label"] for n in graph["nodes"])
            assert "PRIVATE-" not in json.dumps(graph)
        path.write_text(path.read_text().replace('"old"', '"changed"'))
        with pytest.raises(ReviewConflict):
            service.execute("workflow.graph", {"source": refs[0]})


def test_workspace_qualified_source_required_for_authenticated_reader(tmp_path):
    _, refs = saved(tmp_path)
    actor = Principal(
        "viewer", "Viewer", "alpha", "viewer", ROLE_SCOPES["viewer"], "key"
    )
    with closing(
        ResearchService(tmp_path, workspace_id="alpha", local_mode=False)
    ) as service:
        source = {**refs[0], "workspace_id": "alpha"}
        graph = service.execute("workflow.graph", {"source": source}, actor=actor)
        assert graph["source"] == source
        for invalid in [refs[0], {**refs[0], "workspace_id": "beta"}]:
            with pytest.raises(AccessDenied):
                service.execute("workflow.graph", {"source": invalid}, actor=actor)


def test_workspace_evidence_uses_canonical_graph_and_records_digest(tmp_path):
    _, refs = saved(tmp_path, files={"workflow_evidence": "trace.json"})
    evidence = tmp_path / "saved/artifacts/trace.json"
    evidence.parent.mkdir(parents=True)
    evidence.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "trajectory": [
                    {"role": "assistant", "content": "Retained sidecar response"}
                ],
            }
        )
    )
    with closing(ResearchService(tmp_path)) as service:
        graph = service.execute("workflow.graph", {"source": refs[0]})
    assert graph["coverage"]["source"] == "workflow_evidence"
    assert "Retained sidecar response" in json.dumps(graph)


@pytest.mark.parametrize("kind", ["absolute", "parent", "symlink", "origin"])
def test_host_and_cross_run_artifacts_are_never_read(tmp_path, monkeypatch, kind):
    root = tmp_path / "workspace"
    outside = tmp_path / "host-secret.json"
    outside.write_text('{"schema_version":1,"trajectory":[{"content":"HOST-PRIVATE"}]}')
    reference = str(outside) if kind == "absolute" else "trace.json"
    if kind == "parent":
        reference = "../../../host-secret.json"
    path, refs = saved(root, files={"workflow_evidence": reference})
    if kind == "symlink":
        (root / "saved/artifacts").mkdir(parents=True)
        (root / "saved/artifacts/trace.json").symlink_to(outside)
    if kind == "origin":
        records = [json.loads(line) for line in path.read_text().splitlines()]
        records[0]["artifact_origin"] = str(tmp_path)
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        refs[0]["sha256"] = digest(records[0])
    real_read = scoped_evidence.read_bytes
    reads = []

    def checked_read(root, name, **kwargs):
        reads.append((root, name))
        return real_read(root, name, **kwargs)

    monkeypatch.setattr(scoped_evidence, "read_bytes", checked_read)
    with closing(ResearchService(root)) as service:
        graph = service.execute("workflow.graph", {"source": refs[0]})
    assert "HOST-PRIVATE" not in json.dumps(graph)
    assert any(
        "evidence_unavailable" in gap for gap in graph["coverage"]["diagnostics"]
    )
    assert all(
        r == root and not str(n).startswith("/") and ".." not in str(n)
        for r, n in reads
    )


def test_artifact_change_during_read_requires_reload(tmp_path, monkeypatch):
    _, refs = saved(tmp_path, files={"workflow_evidence": "trace.json"})
    path = tmp_path / "saved/artifacts/trace.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"schema_version":1}')
    original = scoped_evidence._WorkspaceArtifacts.information_flow

    def mutate(self, record):
        result = original(self, record)
        path.write_text('{"schema_version":2}')
        return result

    monkeypatch.setattr(scoped_evidence._WorkspaceArtifacts, "information_flow", mutate)
    with (
        closing(ResearchService(tmp_path)) as service,
        pytest.raises(ReviewConflict, match="changed"),
    ):
        service.execute("workflow.graph", {"source": refs[0]})


def test_external_declared_artifact_requires_verified_local_retention(tmp_path):
    payload = (
        b'{"schema_version":1,"trajectory":[{"role":"assistant","content":"Retained"}]}'
    )
    identity = hashlib.sha256(payload).hexdigest()
    reference = {
        "access": "read_only_post_run",
        "path": "/unavailable/original.json",
        "sha256": identity,
        "bytes": len(payload),
    }
    _, refs = saved(tmp_path, files={"workflow_evidence": reference})
    path = tmp_path / "saved/artifacts/retained" / identity / "original.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(payload)
    with closing(ResearchService(tmp_path)) as service:
        graph = service.execute("workflow.graph", {"source": refs[0]})
        assert "Retained" in json.dumps(graph)
        path.write_bytes(payload.replace(b"Retained", b"Tampered"))
        graph = service.execute("workflow.graph", {"source": refs[0]})
        assert "Tampered" not in json.dumps(graph)
        assert any("content changed" in gap for gap in graph["coverage"]["diagnostics"])


def test_evidence_has_a_cumulative_read_budget(tmp_path, monkeypatch):
    _, refs = saved(tmp_path, files={"workflow_evidence": "trace.json"})
    path = tmp_path / "saved/artifacts/trace.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"schema_version":1,"extra":"' + "x" * 50 + '"}')
    monkeypatch.setattr(scoped_evidence, "SOURCE_LIMIT", 16)
    with closing(ResearchService(tmp_path)) as service:
        graph = service.execute("workflow.graph", {"source": refs[0]})
    assert any(
        "evidence_unavailable" in gap for gap in graph["coverage"]["diagnostics"]
    )
