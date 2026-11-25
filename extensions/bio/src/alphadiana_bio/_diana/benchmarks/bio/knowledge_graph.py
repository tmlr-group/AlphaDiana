"""Content-bound public KG snapshots and bounded read-only neighborhood queries.

Graph relations are evidence, never calibrated perturbation effects. Preparation
owns source-specific parsing; this module does not fetch data or access labels.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from alphadiana.benchmarks.bio.content import ContentReference
from alphadiana.benchmarks.bio.score_artifact import BoundFile, Name, Strict


class KGFileReference(Strict):
    """Independent input and approval paths for a KG artifact."""

    path: Name
    reference_path: Name

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_reference(cls, value):
        if isinstance(value, ContentReference):
            value = value.model_dump()
        if isinstance(value, dict) and value.get("format") == "json":
            value = {key: item for key, item in value.items() if key != "format"}
        if isinstance(value, BoundFile):
            value = value.model_dump()
        if isinstance(value, dict) and "sha256" in value:
            return {key: item for key, item in value.items() if key != "sha256"}
        return value


class KGSource(Strict):
    source_id: Literal["vcworld", "primekg", "hetionet", "pertkge", "biokg"]
    revision: Name
    citation_url: Name
    license: Name
    coverage: Literal["complete", "subset"]
    selection: Name
    format: Literal[
        "primekg_csv",
        "hetionet_json",
        "hetionet_tsv",
        "biokg_tsv",
        "pertkge_tsv",
        "vcworld_json",
    ]
    inputs: dict[str, KGFileReference] = Field(min_length=1)
    evidence_kind: Literal["background", "experimental_effect", "unclassified"] = (
        "background"
    )

    @model_validator(mode="after")
    def source_format_matches(self):
        if not self.format.startswith(self.source_id + "_"):
            raise ValueError("KG source and parser format disagree")
        if self.evidence_kind == "background" and any(
            k in {"effect", "test", "labels"} for k in self.inputs
        ):
            raise ValueError(
                "experimental outcomes cannot be labeled background KG knowledge"
            )
        if set(self.inputs) - {
            "nodes",
            "edges",
            "graph",
            "cause",
            "process",
            "effect",
            "test",
            "metagraph",
        }:
            raise ValueError("unsupported KG input roles")
        roles = set(self.inputs)
        required, allowed = {
            "primekg_csv": ({"edges"}, {"edges"}),
            "hetionet_json": ({"graph"}, {"graph"}),
            "hetionet_tsv": ({"nodes", "edges"}, {"nodes", "edges"}),
            "vcworld_json": ({"nodes", "edges"}, {"nodes", "edges"}),
            "biokg_tsv": ({"edges"}, {"edges"}),
            "pertkge_tsv": (set(), {"cause", "process", "effect", "test"}),
        }[self.format]
        if not required <= roles or not roles <= allowed:
            raise ValueError("KG input roles do not match the selected format")
        return self


class KGNode(Strict):
    node_id: Name
    source_id: Name
    raw_id: Name
    kind: Name
    name: Name
    namespace: Name
    attributes: dict = Field(default_factory=dict)


class KGEdge(Strict):
    edge_id: Name
    source_id: Name
    subject: Name
    relation: Name
    object: Name
    directed: bool | None = None
    causal_sign: Literal["positive", "negative", "unknown"] = "unknown"
    evidence_kind: Literal["background", "experimental_effect", "unclassified"]
    locator: Name
    attributes: dict = Field(default_factory=dict)


class KGSnapshotManifest(Strict):
    schema_version: Literal[1, 2] = 1
    database: KGFileReference
    sources: tuple[KGSource, ...] = Field(min_length=1)
    node_count: int = Field(ge=1)
    edge_count: int = Field(ge=1)
    preparation_revision: Literal["bio-kg-curation-v1", "bio-kg-curation-v2"] = (
        "bio-kg-curation-v1"
    )

    @model_validator(mode="after")
    def unique_sources(self):
        if len({s.source_id for s in self.sources}) != len(self.sources):
            raise ValueError("one revision per KG source is allowed in a snapshot")
        return self


def admit_file(
    path: Path, destination: Path, reference_path: Path, *, limit: int
) -> None:
    """Admit exact source contents; parsers/SQLite own semantic validation."""
    from .content import copy_approved_file

    copy_approved_file(path, reference_path, destination, limit=limit)


class KnowledgeGraphSnapshot:
    """One privately admitted database; close it after the owning task/service."""

    def __init__(
        self,
        manifest: KGFileReference | BoundFile | ContentReference | dict,
        *,
        base: Path,
        max_database_bytes: int = 8 * 1024**3,
    ):
        if type(max_database_bytes) is not int or max_database_bytes < 1:
            raise ValueError("KG database byte budget must be a positive integer")
        manifest = KGFileReference.model_validate(manifest)
        payload = ContentReference(**manifest.model_dump()).read(base)
        self.manifest = KGSnapshotManifest.model_validate_json(payload)
        self._temporary = tempfile.TemporaryDirectory(prefix="diana-kg-")
        self._db = None
        self._closed = False
        try:
            directory = (base / manifest.path).resolve().parent
            target = Path(self._temporary.name) / "graph.sqlite3"
            admit_file(
                directory / self.manifest.database.path,
                target,
                directory / self.manifest.database.reference_path,
                limit=max_database_bytes,
            )
            self._db = sqlite3.connect(
                target.as_uri() + "?mode=ro&immutable=1",
                uri=True,
                check_same_thread=False,
            )
            self._db.execute("PRAGMA query_only=ON")
            self._db.execute("PRAGMA trusted_schema=OFF")
            if self._db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("KG database integrity check failed")
            if (
                self._db.execute("SELECT count(*) FROM nodes").fetchone()[0]
                != self.manifest.node_count
                or self._db.execute("SELECT count(*) FROM edges").fetchone()[0]
                != self.manifest.edge_count
            ):
                raise ValueError("KG database counts disagree with its manifest")
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._db is not None:
            self._db.close()
        self._temporary.cleanup()

    def _require_open(self):
        if self._closed:
            raise RuntimeError("KG snapshot is closed")

    def lookup(self, value: str, *, limit: int = 10) -> dict:
        """Exact ID/name lookup; ambiguity is returned rather than guessed away."""
        self._require_open()
        if (
            not isinstance(value, str)
            or not value.strip()
            or type(limit) is not int
            or not 1 <= limit <= 50
        ):
            raise ValueError("KG lookup requires a named entity and limit 1..50")
        rows = self._db.execute(
            "SELECT payload FROM nodes WHERE node_id=? OR raw_id=? OR name=? ORDER BY node_id LIMIT ?",
            (value, value, value, limit + 1),
        ).fetchall()
        return {
            "nodes": [json.loads(r[0]) for r in rows[:limit]],
            "truncated": len(rows) > limit,
            "source_revisions": {
                s.source_id: s.revision for s in self.manifest.sources
            },
        }

    def query(
        self,
        node_ids,
        *,
        max_hops: int = 1,
        max_edges: int = 20,
        relations=(),
        include_experimental_effects: bool = False,
    ) -> dict:
        """Bounded undirected exploration; returned edges retain source semantics."""
        self._require_open()
        if (
            isinstance(node_ids, (str, bytes))
            or len(node_ids) > 50
            or any(not isinstance(n, str) or not n for n in node_ids)
            or len(set(node_ids)) != len(node_ids)
        ):
            raise ValueError("KG query requires at most 50 unique node IDs")
        if (
            type(max_hops) is not int
            or not 1 <= max_hops <= 2
            or type(max_edges) is not int
            or not 1 <= max_edges <= 100
            or type(include_experimental_effects) is not bool
        ):
            raise ValueError("KG query exceeds its traversal/result bounds")
        if (
            isinstance(relations, (str, bytes))
            or len(relations) > 50
            or any(not isinstance(r, str) or not r for r in relations)
            or len(set(relations)) != len(relations)
        ):
            raise ValueError("KG relation filters require at most 50 unique names")
        known, missing = set(), []
        for node in node_ids:
            if self._db.execute(
                "SELECT 1 FROM nodes WHERE node_id=?", (node,)
            ).fetchone():
                known.add(node)
            else:
                missing.append(node)
        frontier = sorted(known)
        seen = set(known)
        edges = {}
        truncated = False
        for _ in range(max_hops):
            following = set()
            for node in frontier:
                remaining = max_edges - len(edges)
                clauses = ["(subject=? OR object=?)"]
                params = [node, node]
                if not include_experimental_effects:
                    clauses.append("evidence_kind='background'")
                if relations:
                    clauses.append(
                        "relation IN (" + ",".join("?" for _ in relations) + ")"
                    )
                    params.extend(relations)
                if edges:
                    clauses.append(
                        "edge_id NOT IN (" + ",".join("?" for _ in edges) + ")"
                    )
                    params.extend(edges)
                rows = self._db.execute(
                    "SELECT edge_id,payload FROM edges WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY edge_id LIMIT ?",
                    (*params, remaining + 1),
                ).fetchall()
                if len(rows) > remaining:
                    truncated = True
                for ident, raw in rows[:remaining]:
                    edge = json.loads(raw)
                    edges[ident] = edge
                    following.update((edge["subject"], edge["object"]))
            frontier = sorted(following - seen)
            seen.update(following)
            if not frontier:
                break
        nodes = [
            json.loads(
                self._db.execute(
                    "SELECT payload FROM nodes WHERE node_id=?", (n,)
                ).fetchone()[0]
            )
            for n in sorted(seen)
        ]
        return {
            "schema_version": 2,
            "nodes": nodes,
            "edges": [edges[k] for k in sorted(edges)],
            "missing_node_ids": missing,
            "truncated": truncated,
            "max_hops": max_hops,
            "max_edges": max_edges,
            "experimental_effects_enabled": include_experimental_effects,
            "coverage": "subset"
            if any(s.coverage == "subset" for s in self.manifest.sources)
            else "complete",
            "warnings": [
                "Snapshot includes declared subsets; missing evidence does not establish biological absence."
            ]
            if any(s.coverage == "subset" for s in self.manifest.sources)
            else [],
            "sources": [
                {
                    **s.model_dump(mode="json", exclude={"inputs"}),
                    "input_roles": sorted(s.inputs),
                }
                for s in self.manifest.sources
            ],
            "semantics": "neighborhood evidence; not a causal path or calibrated perturbation effect",
        }


SCHEMA_MODELS = {
    "bio_kg_snapshot": KGSnapshotManifest,
    "bio_kg_node": KGNode,
    "bio_kg_edge": KGEdge,
}
