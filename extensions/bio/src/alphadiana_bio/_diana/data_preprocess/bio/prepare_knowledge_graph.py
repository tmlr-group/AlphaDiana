"""Prepare five published KG formats into a pinned, indexed public snapshot.

This command consumes operator-owned local files. It never fetches data, loads
pickle, runs a model, or silently truncates a graph. Subsets must be declared.
"""

from __future__ import annotations

import argparse
import bz2
import csv
import gzip
import hashlib
import io
import json
import math
import shutil
import sqlite3
import tempfile
import zipfile
from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import quote

from alphacore.storage import atomic_json

from alphadiana.benchmarks.bio.knowledge_graph import (
    KGEdge,
    KGNode,
    KGSnapshotManifest,
    KGSource,
    admit_file,
)
from alphadiana.benchmarks.bio.score_artifact import BoundFile, canonical_digest


def _name(value):
    if type(value) not in (str, int) or not str(value).strip():
        raise ValueError("KG identity fields must be named strings or integers")
    return str(value)


def _key(source, kind, raw, namespace=""):
    return (
        source
        + ":"
        + quote(_name(kind), safe="")
        + ":"
        + quote(namespace + ":" + _name(raw), safe="")
    )


def _node(source, kind, raw, name=None, namespace="", attributes=None):
    return KGNode(
        node_id=_key(source, kind, raw, namespace),
        source_id=source,
        kind=_name(kind),
        raw_id=_name(raw),
        name=_name(raw if name is None else name),
        namespace=namespace or source,
        attributes=attributes or {},
    )


def _annotations(value):
    # VCWorld's official JSON uses NaN for missing annotations. This explicit
    # missing-value projection never applies to required IDs or effect values.
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {k: _annotations(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_annotations(v) for v in value]
    return value


@contextmanager
def _text(path):
    opener = (
        gzip.open
        if path.suffix == ".gz"
        else bz2.open
        if path.suffix == ".bz2"
        else open
    )
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        yield stream


class _JSONStream:
    """Incrementally decode bounded records from large publisher JSON arrays."""

    def __init__(self, stream):
        self.stream, self.buffer, self.position, self.eof = stream, "", 0, False
        self.decoder = json.JSONDecoder()

    def _more(self):
        chunk = self.stream.read(65536)
        self.eof = not chunk
        self.buffer = self.buffer[self.position :] + chunk
        self.position = 0
        if len(self.buffer) > 2 * 1024 * 1024:
            raise ValueError("KG JSON record exceeds 2 MiB")

    def peek(self):
        while True:
            while (
                self.position < len(self.buffer)
                and self.buffer[self.position].isspace()
            ):
                self.position += 1
            if self.position < len(self.buffer):
                return self.buffer[self.position]
            previous = len(self.buffer) - self.position
            self._more()
            if len(self.buffer) == previous:
                raise ValueError("unexpected end of KG JSON")

    def take(self, expected):
        if self.peek() != expected:
            raise ValueError("unexpected KG JSON delimiter")
        self.position += 1

    def value(self):
        self.peek()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.position)
                if end == len(self.buffer) and not self.eof:
                    # A scalar may end at the buffer boundary while more digits
                    # remain in the stream. Do not accept a partial number.
                    self._more()
                    continue
                if end < len(self.buffer) and self.buffer[end] not in " \t\r\n,:]}":
                    # raw_decode accepts the numeric prefix of "1.2e" or "1.".
                    # Refill before accepting it as a complete scalar token.
                    raise json.JSONDecodeError(
                        "incomplete KG JSON token", self.buffer, end
                    )
                self.position = end
                return value
            except json.JSONDecodeError:
                previous = self.buffer[self.position :]
                self._more()
                if self.buffer == previous:
                    raise ValueError("malformed KG JSON") from None

    def array(self):
        self.take("[")
        if self.peek() == "]":
            self.take("]")
            return
        while True:
            yield self.value()
            marker = self.peek()
            if marker == "]":
                self.take("]")
                return
            self.take(",")

    def finish(self):
        if self.buffer[self.position :].strip():
            raise ValueError("trailing KG JSON content")
        for chunk in iter(lambda: self.stream.read(65536), ""):
            if chunk.strip():
                raise ValueError("trailing KG JSON content")


def _json_events(path):
    with _text(path) as stream:
        data = _JSONStream(stream)
        if data.peek() == "[":
            for row in data.array():
                yield "item", row
            data.finish()
            return
        data.take("{")
        while data.peek() != "}":
            key = data.value()
            if not isinstance(key, str):
                raise ValueError("KG JSON object requires named keys")
            data.take(":")
            if key in {"nodes", "edges", "links"}:
                for row in data.array():
                    yield key, row
            else:
                yield "metadata:" + key, data.value()
            if data.peek() == "}":
                break
            data.take(",")
            if data.peek() == "}":
                raise ValueError("trailing comma in KG JSON object")
        data.take("}")
        data.finish()


def _rows(source, paths):
    """Yield node records or (subject, relation, object, attributes, locator, kind, direction)."""
    sid = source.source_id
    if source.format == "primekg_csv":
        with _text(paths["edges"]) as stream:
            reader = csv.DictReader(stream)
            required = {
                "relation",
                "x_id",
                "x_type",
                "x_name",
                "x_source",
                "y_id",
                "y_type",
                "y_name",
                "y_source",
            }
            if not required <= set(reader.fieldnames or ()):
                raise ValueError("PrimeKG CSV header mismatch")
            for index, row in enumerate(reader, 2):
                a = _node(
                    sid, row["x_type"], row["x_id"], row["x_name"], row["x_source"]
                )
                b = _node(
                    sid, row["y_type"], row["y_id"], row["y_name"], row["y_source"]
                )
                yield a
                yield b
                yield (
                    a.node_id,
                    _name(row["relation"]),
                    b.node_id,
                    row,
                    f"edges:row:{index}",
                    source.evidence_kind,
                    None,
                )
    elif source.format in {"biokg_tsv", "pertkge_tsv"}:
        roles = [
            r for r in ("edges", "cause", "process", "effect", "test") if r in paths
        ]
        if not roles:
            raise ValueError("triplet source requires a named input role")
        for role in roles:
            with ExitStack() as stack:
                if source.format == "biokg_tsv" and paths[role].suffix == ".zip":
                    archive = stack.enter_context(zipfile.ZipFile(paths[role]))
                    raw = stack.enter_context(archive.open("biokg.links.tsv"))
                    stream = stack.enter_context(
                        io.TextIOWrapper(raw, encoding="utf-8", newline="")
                    )
                else:
                    stream = stack.enter_context(_text(paths[role]))
                for index, row in enumerate(csv.reader(stream, delimiter="\t"), 1):
                    if len(row) != 3:
                        raise ValueError(
                            "KG triplet must contain exactly head, relation, tail"
                        )
                    a = _node(sid, "entity", row[0])
                    b = _node(sid, "entity", row[2])
                    yield a
                    yield b
                    kind = (
                        "experimental_effect"
                        if role in {"effect", "test"}
                        else source.evidence_kind
                    )
                    yield (
                        a.node_id,
                        _name(row[1]),
                        b.node_id,
                        {"input_role": role},
                        f"{role}:row:{index}",
                        kind,
                        None,
                    )
    elif source.format == "hetionet_tsv":
        if "nodes" not in paths:
            raise ValueError("Hetionet TSV requires its node table")
        nodes = {}
        with _text(paths["nodes"]) as stream:
            reader = csv.DictReader(stream, delimiter="\t")
            if not {"id", "name", "kind"} <= set(reader.fieldnames or ()):
                raise ValueError("Hetionet node header mismatch")
            for row in reader:
                n = _node(sid, row["kind"], row["id"], row["name"])
                nodes[row["id"]] = n.node_id
                yield n
        with _text(paths["edges"]) as stream:
            reader = csv.DictReader(stream, delimiter="\t")
            if not {"source", "metaedge", "target"} <= set(reader.fieldnames or ()):
                raise ValueError("Hetionet edge header mismatch")
            for index, row in enumerate(reader, 2):
                a, b = nodes[row["source"]], nodes[row["target"]]
                if "<" in row["metaedge"]:
                    a, b = b, a
                yield (
                    a,
                    _name(row["metaedge"]),
                    b,
                    row,
                    f"edges:row:{index}",
                    source.evidence_kind,
                    ">" in row["metaedge"] or "<" in row["metaedge"],
                )
    elif source.format == "hetionet_json":
        edge_index = 0
        for kind, row in _json_events(paths["graph"]):
            if kind.startswith("metadata:"):
                continue
            if kind == "nodes":
                raw = _name(row["kind"]) + "::" + _name(row["identifier"])
                yield _node(
                    sid,
                    row["kind"],
                    raw,
                    row.get("name", raw),
                    attributes=row.get("data", {}),
                )
            elif kind == "edges":
                edge_index += 1
                endpoints = []
                for key in ("source_id", "target_id"):
                    value = row[key]
                    if not isinstance(value, list) or len(value) != 2:
                        raise ValueError("Hetionet edge endpoint mismatch")
                    n = _node(sid, value[0], _name(value[0]) + "::" + _name(value[1]))
                    yield n
                    endpoints.append(n.node_id)
                direction = row["direction"]
                if direction not in {"both", "forward", "backward"}:
                    raise ValueError("unknown Hetionet direction")
                if direction == "backward":
                    endpoints.reverse()
                yield (
                    endpoints[0],
                    _name(row["kind"]),
                    endpoints[1],
                    {**row.get("data", {}), "source_direction": direction},
                    f"graph:edge:{edge_index}",
                    source.evidence_kind,
                    direction != "both",
                )
    elif source.format == "vcworld_json":
        if "nodes" not in paths or "edges" not in paths:
            raise ValueError("VCWorld requires separate official node and edge arrays")
        for _, row in _json_events(paths["nodes"]):
            yield _node(
                sid, row["node_type"], row["entity_id"], attributes=_annotations(row)
            )
        for index, (_, row) in enumerate(_json_events(paths["edges"]), 1):
            a = _node(sid, row["src_type"], row["src_id"])
            b = _node(sid, row["dst_type"], row["dst_id"])
            yield a
            yield b
            yield (
                a.node_id,
                _name(row["relation_type"]),
                b.node_id,
                _annotations(row),
                f"edges:item:{index}",
                source.evidence_kind,
                None,
            )
    else:
        raise ValueError("unsupported KG source format")


def prepare_snapshot(
    sources,
    *,
    base: Path,
    out: Path,
    max_input_bytes: int = 4 * 1024**3,
    max_edges: int = 20_000_000,
    max_nodes: int = 2_000_000,
) -> BoundFile:
    """Publish a new snapshot once; incomplete preparation never has a manifest."""
    if any(
        type(v) is not int or v < 1 for v in (max_input_bytes, max_edges, max_nodes)
    ):
        raise ValueError("KG preparation budgets must be positive integers")
    parsed = tuple(
        s if isinstance(s, KGSource) else KGSource.model_validate_json(json.dumps(s))
        for s in sources
    )
    if not parsed or len({s.source_id for s in parsed}) != len(parsed):
        raise ValueError("KG sources must be nonempty and unique")
    out.mkdir(parents=True, exist_ok=False)
    db = sqlite3.connect(out / "graph.sqlite3")
    # A 200k-row PrimeKG comparison took 34.0s with SQLite's default cache
    # versus 11.7s at 64 MiB. Bound memory while keeping large indexes useful.
    db.execute("PRAGMA cache_size=-65536")
    edge_count = 0
    node_count = 0
    # Keep bounded actual JSON values for recent repeated hub-node inputs.
    recent_nodes = OrderedDict()
    try:
        db.executescript("""CREATE TABLE nodes (node_id TEXT PRIMARY KEY,raw_id TEXT NOT NULL,name TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE INDEX node_raw ON nodes(raw_id); CREATE INDEX node_name ON nodes(name);
        CREATE TABLE edges (edge_id TEXT PRIMARY KEY,subject TEXT NOT NULL,object TEXT NOT NULL,relation TEXT NOT NULL,evidence_kind TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE INDEX edge_subject ON edges(subject); CREATE INDEX edge_object ON edges(object);""")
        with tempfile.TemporaryDirectory(prefix="diana-kg-inputs-") as temporary:
            for source in parsed:
                paths = {}
                for role, ref in source.inputs.items():
                    if ref.reference_path is None:
                        raise ValueError(
                            "KG source input requires an independent reference_path"
                        )
                    target = Path(temporary) / (
                        source.source_id + "-" + role + "".join(Path(ref.path).suffixes)
                    )
                    admit_file(
                        base / ref.path,
                        target,
                        base / ref.reference_path,
                        limit=max_input_bytes,
                    )
                    paths[role] = target
                for item in _rows(source, paths):
                    if isinstance(item, KGNode):
                        value = item.model_dump(mode="json")
                        node_input = json.dumps(value, sort_keys=True, allow_nan=False)
                        if recent_nodes.get(item.node_id) == node_input:
                            recent_nodes.move_to_end(item.node_id)
                            continue
                        old = db.execute(
                            "SELECT payload FROM nodes WHERE node_id=?", (item.node_id,)
                        ).fetchone()
                        if old is None:
                            node_count += 1
                            if node_count > max_nodes:
                                raise ValueError(
                                    "KG node budget exceeded; no graph was published"
                                )
                        if old:
                            previous = json.loads(old[0])
                            if value["name"] == value["raw_id"]:
                                value["name"] = previous["name"]
                            if (
                                previous["name"] != previous["raw_id"]
                                and value["name"] != previous["name"]
                            ):
                                names = set(
                                    previous["attributes"].get(
                                        "source_name_variants", ()
                                    )
                                )
                                names.update((previous["name"], value["name"]))
                                value["attributes"]["source_name_variants"] = sorted(
                                    names
                                )
                                value["name"] = previous["name"]
                            value["attributes"] = {
                                **previous["attributes"],
                                **value["attributes"],
                            }
                        raw = json.dumps(value, sort_keys=True, allow_nan=False)
                        db.execute(
                            "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?)",
                            (item.node_id, item.raw_id, value["name"], raw),
                        )
                        if len(node_input) <= 65536:
                            recent_nodes[item.node_id] = node_input
                            recent_nodes.move_to_end(item.node_id)
                        else:
                            recent_nodes.pop(item.node_id, None)
                        if len(recent_nodes) > 128:
                            recent_nodes.popitem(last=False)
                    else:
                        a, relation, b, attributes, locator, kind, directed = item
                        edge_count += 1
                        if edge_count > max_edges:
                            raise ValueError(
                                "KG edge budget exceeded; no graph was published"
                            )
                        edge = KGEdge(
                            edge_id=canonical_digest(
                                [source.source_id, source.revision, locator]
                            ),
                            source_id=source.source_id,
                            subject=a,
                            relation=relation,
                            object=b,
                            directed=directed,
                            evidence_kind=kind,
                            locator=locator,
                            attributes=attributes,
                        )
                        raw = json.dumps(
                            edge.model_dump(mode="json"),
                            sort_keys=True,
                            allow_nan=False,
                        )
                        db.execute(
                            "INSERT INTO edges VALUES (?,?,?,?,?,?)",
                            (edge.edge_id, a, b, relation, kind, raw),
                        )
        db.commit()
        count = db.execute("SELECT count(*) FROM nodes").fetchone()[0]
        db.close()
        h = hashlib.sha256()
        with (out / "graph.sqlite3").open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
        digest = "sha256:" + h.hexdigest()
        shutil.copyfile(out / "graph.sqlite3", out / "graph.reference.sqlite3")
        (out / "graph.reference.sqlite3").chmod(0o400)
        manifest = KGSnapshotManifest(
            database=BoundFile(
                path="graph.sqlite3",
                sha256=digest,
                reference_path="graph.reference.sqlite3",
            ),
            sources=parsed,
            node_count=count,
            edge_count=edge_count,
        )
        atomic_json(out / "manifest.reference.json", manifest.model_dump(mode="json"))
        atomic_json(out / "manifest.json", manifest.model_dump(mode="json"))
        payload = (out / "manifest.json").read_bytes()
        return BoundFile(
            path=str((out / "manifest.json").resolve()),
            sha256="sha256:" + hashlib.sha256(payload).hexdigest(),
            reference_path=str((out / "manifest.reference.json").resolve()),
        )
    except BaseException:
        db.close()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    specification = json.loads(args.spec.read_bytes())
    if not isinstance(specification, dict) or set(specification) != {"sources"}:
        raise ValueError("KG preparation spec requires sources only")
    result = prepare_snapshot(
        specification["sources"], base=args.spec.resolve().parent, out=args.out
    )
    print(result.model_dump_json())


if __name__ == "__main__":
    main()
