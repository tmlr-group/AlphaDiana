"""Constructed publisher-format fixtures; no biological efficacy assertions."""

import json

import pytest

from alphadiana.benchmarks.bio.knowledge_graph import (
    KGFileReference,
    KGSource,
    KnowledgeGraphSnapshot,
)
from alphadiana.data_preprocess.bio.prepare_knowledge_graph import (
    _json_events,
    prepare_snapshot,
)


def bind(path):
    reference = path.with_name(path.name + ".approved")
    reference.write_bytes(path.read_bytes())
    return KGFileReference(
        path=str(path),
        reference_path=str(reference),
    )


def source(
    tmp_path,
    sid="pertkge",
    fmt="pertkge_tsv",
    *,
    files=None,
    evidence_kind="background",
):
    files = files or {
        "process": "A\trelates_to\tB\nB\trelates_to\tC\nA\trelates_to\tD\n"
    }
    refs = {}
    for role, content in files.items():
        path = tmp_path / (sid + "-" + role)
        path.write_text(content)
        refs[role] = bind(path)
    return KGSource(
        source_id=sid,
        revision="constructed-v1",
        citation_url="https://example.org/kg",
        license="constructed fixture",
        coverage="subset",
        selection="all constructed rows",
        format=fmt,
        inputs=refs,
        evidence_kind=evidence_kind,
    )


@pytest.mark.parametrize(
    "sid,fmt,files",
    [
        (
            "primekg",
            "primekg_csv",
            {
                "edges": "relation,x_id,x_type,x_name,x_source,y_id,y_type,y_name,y_source\nppi,1,gene/protein,A,NCBI,2,gene/protein,B,NCBI\n"
            },
        ),
        ("biokg", "biokg_tsv", {"edges": "A\tDRUG_TARGET\tB\n"}),
        ("pertkge", "pertkge_tsv", {"process": "A\tPPI\tB\n"}),
        (
            "hetionet",
            "hetionet_tsv",
            {
                "nodes": "id\tname\tkind\nGene::1\tA\tGene\nGene::2\tB\tGene\n",
                "edges": "source\tmetaedge\ttarget\nGene::1\tGr>G\tGene::2\n",
            },
        ),
        (
            "hetionet",
            "hetionet_json",
            {
                "graph": json.dumps(
                    {
                        "nodes": [
                            {
                                "kind": "Gene",
                                "identifier": 1,
                                "name": "A",
                                "data": {"license": "source term"},
                            },
                            {"kind": "Gene", "identifier": 2, "name": "B", "data": {}},
                        ],
                        "edges": [
                            {
                                "source_id": ["Gene", 1],
                                "target_id": ["Gene", 2],
                                "kind": "regulates",
                                "direction": "backward",
                                "data": {"source": "constructed"},
                            }
                        ],
                    }
                )
            },
        ),
        (
            "vcworld",
            "vcworld_json",
            {
                "nodes": '[{"node_type":"gene","entity_id":"A","annotation":NaN}]',
                "edges": '[{"src_type":"gene","dst_type":"gene","src_id":"A","dst_id":"B","relation_type":"bioplex_ppi","source":"BioPlex","annotation":NaN}]',
            },
        ),
    ],
)
def test_publisher_formats_preserve_source_evidence(tmp_path, sid, fmt, files):
    src = source(tmp_path, sid, fmt, files=files)
    ref = prepare_snapshot([src], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        node = graph.lookup("A")["nodes"][0]
        result = graph.query([node["node_id"]])
        assert len(result["edges"]) == 1
        edge = result["edges"][0]
        assert edge["source_id"] == sid and edge["causal_sign"] == "unknown"
        assert edge["locator"] and edge["edge_id"].startswith(sid + "/")
        assert graph.lookup("A")["source_revisions"] == {sid: src.revision}
        assert result["sources"][0]["coverage"] == "subset"
        assert result["sources"][0]["input_roles"] == sorted(src.inputs)
        assert result["sources"][0]["revision"] == src.revision
        assert "inputs" not in result["sources"][0]
        if fmt == "hetionet_json":
            assert edge["locator"] == "graph:edge:1"
            assert edge["directed"] is True
            assert (
                edge["object"] == node["node_id"]
            )  # backward is normalized explicitly
            assert node["attributes"]["license"] == "source term"
        if sid == "vcworld":
            assert node["attributes"]["annotation"] is None
            assert edge["attributes"]["annotation"] is None
    graph.close()
    with pytest.raises(RuntimeError, match="closed"):
        graph.query([])


def test_bounded_traversal_filters_unknowns_and_empty_lookup(tmp_path):
    ref = prepare_snapshot([source(tmp_path)], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        root = graph.lookup("A")["nodes"][0]["node_id"]
        assert len(graph.query([root], max_hops=2)["edges"]) == 3
        assert len(graph.query([root])["edges"]) == 2
        assert graph.query([root], max_edges=1)["truncated"]
        assert not graph.query([root], relations=["missing"])["edges"]
        assert graph.query(["missing"])["missing_node_ids"] == ["missing"]
        assert graph.query([])["nodes"] == []
        for kwargs in (
            {"max_hops": 3},
            {"max_edges": 101},
            {"max_edges": True},
            {"relations": ["x"] * 51},
        ):
            with pytest.raises(ValueError):
                graph.query([root], **kwargs)


def test_experimental_effects_require_explicit_admission_and_remain_excluded(tmp_path):
    with pytest.raises(ValueError, match="experimental"):
        source(tmp_path, files={"effect": "A\tup\tB\n"})
    src = source(
        tmp_path, files={"effect": "A\tup\tB\n"}, evidence_kind="experimental_effect"
    )
    ref = prepare_snapshot([src], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        node = graph.lookup("A")["nodes"][0]["node_id"]
        assert graph.query([node])["edges"] == []
        edges = graph.query([node], include_experimental_effects=True)["edges"]
        assert edges[0]["evidence_kind"] == "experimental_effect"
        assert edges[0]["causal_sign"] == "unknown"


def test_sources_never_join_on_similar_names(tmp_path):
    a = source(tmp_path, "biokg", "biokg_tsv", files={"edges": "A\tppi\tB\n"})
    b = source(tmp_path)
    ref = prepare_snapshot([a, b], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        matches = graph.lookup("A")["nodes"]
        assert len(matches) == 2
        for node in matches:
            result = graph.query([node["node_id"]], max_hops=2)
            assert {e["source_id"] for e in result["edges"]} == {node["source_id"]}


@pytest.mark.parametrize(
    "failure", ["content", "symlink", "header", "budget", "trailing", "identity"]
)
def test_failed_preparation_never_publishes_a_manifest(tmp_path, failure):
    src = source(tmp_path)
    if failure in {"content", "symlink"}:
        path = tmp_path / "pertkge-process"
        if failure == "content":
            path.write_text("tampered\tx\ty\n")
        else:
            path.rename(tmp_path / "target")
            path.symlink_to(tmp_path / "target")
    elif failure == "header":
        src = source(
            tmp_path, "primekg", "primekg_csv", files={"edges": "wrong,header\n"}
        )
    elif failure in {"trailing", "identity"}:
        nodes = (
            '[{"node_type":"gene","entity_id":NaN}]'
            if failure == "identity"
            else "[] garbage"
        )
        src = source(
            tmp_path, "vcworld", "vcworld_json", files={"nodes": nodes, "edges": "[]"}
        )
    out = tmp_path / "snapshot"
    with pytest.raises((ValueError, OSError)):
        prepare_snapshot(
            [src], base=tmp_path, out=out, max_edges=1 if failure == "budget" else 20
        )
    assert not (out / "manifest.json").exists()


def test_database_content_is_enforced_and_private_copy_survives_replacement(tmp_path):
    ref = prepare_snapshot([source(tmp_path)], base=tmp_path, out=tmp_path / "snapshot")
    db = tmp_path / "snapshot" / "graph.sqlite3"
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        db.write_bytes(b"changed after admission")
        assert len(graph.lookup("A")["nodes"]) == 1
    with pytest.raises(ValueError, match="content differs"):
        KnowledgeGraphSnapshot(ref, base=tmp_path)


def test_equal_bytes_do_not_replace_sqlite_structure_checks(tmp_path):
    import sqlite3

    ref = prepare_snapshot([source(tmp_path)], base=tmp_path, out=tmp_path / "snapshot")
    for name in ("graph.sqlite3", "graph.reference.sqlite3"):
        path = tmp_path / "snapshot" / name
        path.chmod(0o600)
        path.write_bytes(b"matching bytes, invalid database")
    with pytest.raises(sqlite3.DatabaseError):
        KnowledgeGraphSnapshot(ref, base=tmp_path)


def test_large_node_input_does_not_leave_a_stale_deduplication_entry(
    tmp_path, monkeypatch
):
    from alphadiana.benchmarks.bio.knowledge_graph import KGNode
    from alphadiana.data_preprocess.bio import prepare_knowledge_graph as module

    original = module._rows
    seen = []

    def rows(*args):
        for item in original(*args):
            if isinstance(item, KGNode) and item.raw_id == "A":
                seen.append(True)
                attributes = (
                    {"score": 2, "padding": "x" * 70000}
                    if len(seen) == 2
                    else {"score": 1}
                )
                item = item.model_copy(update={"attributes": attributes})
            yield item

    monkeypatch.setattr(module, "_rows", rows)
    src = source(tmp_path, files={"process": "A\tPPI\tB\n" * 3})
    ref = prepare_snapshot([src], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        assert graph.lookup("A")["nodes"][0]["attributes"]["score"] == 1


def test_incremental_json_handles_large_records_without_truncation(tmp_path):
    nodes = [{"node_type": "gene", "entity_id": "A", "annotation": "x" * 140_000}]
    src = source(
        tmp_path,
        "vcworld",
        "vcworld_json",
        files={
            "nodes": json.dumps(nodes),
            "edges": '[{"src_type":"gene","dst_type":"gene","src_id":"A","dst_id":"B","relation_type":"ppi"}]',
        },
    )
    ref = prepare_snapshot([src], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        assert len(graph.lookup("A")["nodes"][0]["attributes"]["annotation"]) == 140_000


def test_streamed_json_metadata_number_crosses_a_read_boundary(tmp_path):
    path = tmp_path / "graph.json"
    prefix = '{"count":'
    path.write_text(
        prefix + " " * (65535 - len(prefix)) + '12345,"nodes":[],"edges":[]}'
    )
    assert list(_json_events(path)) == [("metadata:count", 12345)]
    path.write_text('{"nodes":[],"edges":[],}')
    with pytest.raises(ValueError, match="trailing comma"):
        list(_json_events(path))


@pytest.mark.parametrize("number", ["1.2e3", "1.2e-3", "1.2e+3", "-1.25e2"])
def test_streamed_json_accepts_numeric_tokens_at_every_chunk_boundary(tmp_path, number):
    path = tmp_path / "graph.json"
    prefix = '{"count":'
    for split in range(1, len(number)):
        path.write_text(
            prefix
            + " " * (65536 - split - len(prefix))
            + number
            + ',"nodes":[],"edges":[]}'
        )
        assert list(_json_events(path)) == [("metadata:count", json.loads(number))]


@pytest.mark.parametrize("number", ["1.2e", "1.", "01"])
def test_streamed_json_rejects_incomplete_or_invalid_numbers(tmp_path, number):
    path = tmp_path / "graph.json"
    prefix = '{"count":'
    path.write_text(
        prefix + " " * (65535 - len(prefix)) + number + ',"nodes":[],"edges":[]}'
    )
    with pytest.raises(ValueError):
        list(_json_events(path))


@pytest.mark.parametrize(
    "metaedge,subject,object_,directed",
    [
        ("Gr>G", "Gene::1", "Gene::2", True),
        ("G<rG", "Gene::2", "Gene::1", True),
        ("GiG", "Gene::1", "Gene::2", False),
    ],
)
def test_hetionet_tsv_retains_relation_direction(
    tmp_path, metaedge, subject, object_, directed
):
    src = source(
        tmp_path,
        "hetionet",
        "hetionet_tsv",
        files={
            "nodes": "id\tname\tkind\nGene::1\tA\tGene\nGene::2\tB\tGene\n",
            "edges": "source\tmetaedge\ttarget\nGene::1\t" + metaedge + "\tGene::2\n",
        },
    )
    ref = prepare_snapshot([src], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        a = graph.lookup("A")["nodes"][0]["node_id"]
        result = graph.query([a])
        nodes = {n["node_id"]: n["raw_id"] for n in result["nodes"]}
        (edge,) = result["edges"]
        assert nodes[edge["subject"]] == subject
        assert nodes[edge["object"]] == object_
        assert edge["directed"] is directed
        assert edge["relation"] == metaedge
        assert edge["attributes"] == {
            "source": "Gene::1",
            "metaedge": metaedge,
            "target": "Gene::2",
        }


def test_publisher_names_can_vary_for_the_same_stable_id(tmp_path):
    header = "relation,x_id,x_type,x_name,x_source,y_id,y_type,y_name,y_source\n"
    # Captured PrimeKG names for NCBI 57700; relations/endpoints are constructed.
    rows = [
        "ppi,57700,gene/protein," + name + ",NCBI,2,gene/protein,B,NCBI\n"
        for name in ("FHIP2A", "FAM160B1", "FHIP2A", "FAM160B1")
    ]
    src = source(
        tmp_path, "primekg", "primekg_csv", files={"edges": header + "".join(rows)}
    )
    ref = prepare_snapshot([src], base=tmp_path, out=tmp_path / "snapshot")
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        matches = graph.lookup("57700")["nodes"]
        assert len(matches) == 1
        assert matches[0]["name"] == "FHIP2A"
        assert matches[0]["attributes"]["source_name_variants"] == [
            "FAM160B1",
            "FHIP2A",
        ]
        edges = graph.query([matches[0]["node_id"]])["edges"]
        assert len(edges) == 4
        assert {e["attributes"]["x_name"] for e in edges} == {"FHIP2A", "FAM160B1"}


def test_prepare_open_lookup_and_query_do_not_compute_sha256(tmp_path, monkeypatch):
    import hashlib

    def unexpected_hash(*args, **kwargs):
        pytest.fail("KG preparation and queries must not compute SHA-256")

    monkeypatch.setattr(hashlib, "sha256", unexpected_hash)
    src = source(tmp_path)
    out = tmp_path / "snapshot"
    ref = prepare_snapshot([src], base=tmp_path, out=out)
    assert set(ref.model_dump()) == {"path", "reference_path"}
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["schema_version"] == 2
    assert "sha256" not in json.dumps(manifest)
    with KnowledgeGraphSnapshot(ref, base=tmp_path) as graph:
        match = graph.lookup("A")
        result = graph.query([match["nodes"][0]["node_id"]])
        assert result["edges"] and result["schema_version"] == 2
        assert result["sources"][0]["revision"] == src.revision
        assert "sha256" not in json.dumps(result)


def test_legacy_manifest_with_approvals_reads_without_rebuilding_database(tmp_path):
    out = tmp_path / "snapshot"
    ref = prepare_snapshot([source(tmp_path)], base=tmp_path, out=out)
    manifest = json.loads((out / "manifest.json").read_bytes())
    manifest.update(schema_version=1, preparation_revision="bio-kg-curation-v1")
    old_id = "sha256:" + "a" * 64
    manifest["database"]["sha256"] = old_id
    manifest["sources"][0]["inputs"]["process"]["sha256"] = old_id
    for path in (out / "manifest.json", out / "manifest.reference.json"):
        path.chmod(0o600)
        path.write_text(json.dumps(manifest))
    with KnowledgeGraphSnapshot(
        {**ref.model_dump(), "sha256": old_id}, base=tmp_path
    ) as graph:
        node = graph.lookup("A")["nodes"][0]["node_id"]
        assert graph.query([node])["edges"]
    with pytest.raises(ValueError, match="reference_path"):
        KnowledgeGraphSnapshot({"path": ref.path, "sha256": old_id}, base=tmp_path)
