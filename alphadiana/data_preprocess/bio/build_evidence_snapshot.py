"""Build a content-addressed evidence snapshot from public sources.

This is the preparation step, not a model-callable tool. It reaches the network once,
writes deterministic JSONL, and never runs at Agent time: `bio_retrieve` reads only the
staged snapshot inside the no-network sandbox.

Run it directly:

    python -m alphadiana.data_preprocess.bio.build_evidence_snapshot \\
        --candidate STAT1 --candidate IRF1 --out snapshot.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PUBMED_SEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_SUMMARY = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
PUBMED_ARTICLE_URL = "https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
SNAPSHOT_PROVIDER = "pubmed-eutils"
SNAPSHOT_REVISION = "apollo-bio-pubmed-v1"

# NCBI asks unauthenticated callers to stay at or below three requests per second.
_MIN_REQUEST_INTERVAL_S = 0.4


class EmptyCaptureUnsupported(ValueError):
    """Acquisition succeeded, but the v1 reader cannot consume an empty capture."""

    code = "empty_capture_unsupported"


@dataclass(frozen=True, slots=True)
class SnapshotRequest:
    """One public query per candidate, recorded so the snapshot can be reproduced."""

    candidate_ids: tuple[str, ...]
    query_template: str = '{candidate}[Title/Abstract] AND ("gene expression" OR perturbation)'
    records_per_candidate: int = 5
    evidence_kind: str = "literature"

    def __post_init__(self) -> None:
        if isinstance(self.candidate_ids, (str, bytes)):
            raise ValueError("candidate_ids must be a sequence, not one string")
        candidates = tuple(self.candidate_ids)
        if (
            not candidates
            or any(not isinstance(value, str) or not value.strip() for value in candidates)
            or len(set(candidates)) != len(candidates)
        ):
            raise ValueError("candidate_ids must be unique and non-empty")
        object.__setattr__(self, "candidate_ids", candidates)
        if not isinstance(self.query_template, str) or "{candidate}" not in self.query_template:
            raise ValueError("query_template must interpolate {candidate}")
        try:
            self.query_template.format(candidate=candidates[0])
        except (KeyError, IndexError, ValueError) as exc:
            raise ValueError("query_template has unsupported placeholders") from exc
        if type(self.records_per_candidate) is not int or not 1 <= self.records_per_candidate <= 20:
            raise ValueError("records_per_candidate must be between 1 and 20")
        if self.evidence_kind not in {"literature", "gene", "drug", "pathway"}:
            raise ValueError("evidence_kind is not supported by the v1 snapshot")

    def query_for(self, candidate_id: str) -> str:
        return self.query_template.format(candidate=candidate_id)

    @property
    def query_digest(self) -> str:
        payload = json.dumps(
            {
                "template": self.query_template,
                "candidates": list(self.candidate_ids),
                "records_per_candidate": self.records_per_candidate,
                "evidence_kind": self.evidence_kind,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return f"sha256:{hashlib.sha256(payload.encode()).hexdigest()}"


def _get_json(url: str, params: Mapping[str, str], *, timeout: float) -> Any:
    query = urllib.parse.urlencode({**params, "retmode": "json"})
    request = urllib.request.Request(  # noqa: S310 - fixed https endpoint, no user input in host
        f"{url}?{query}",
        headers={"User-Agent": "AlphaApollo-Bio/1.0 (public evidence snapshot builder)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        if response.status != 200:
            raise RuntimeError(f"public source returned HTTP {response.status}")
        return json.loads(response.read().decode("utf-8"))


def _identifiers(search: Any, *, candidate_id: str) -> list[str]:
    """Separate an empty public result from a provider that failed inside HTTP 200.

    NCBI reports errors in a 200 body, so reading a missing `idlist` as "no literature
    exists" would publish a provider outage as a biological absence.
    """

    result = search.get("esearchresult") if isinstance(search, Mapping) else None
    if not isinstance(result, Mapping):
        raise RuntimeError(f"public source returned no result block for {candidate_id!r}")
    for field in ("ERROR", "error"):
        if result.get(field):
            raise RuntimeError(f"public source failed for {candidate_id!r}: {result[field]}")
    if "idlist" not in result:
        raise RuntimeError(f"public source omitted idlist for {candidate_id!r}")
    ids = result["idlist"]
    if not isinstance(ids, Sequence) or isinstance(ids, (str, bytes)):
        raise RuntimeError(f"public source returned a malformed idlist for {candidate_id!r}")
    if any(
        not isinstance(value, str) or not value.isascii() or not value.isdecimal() for value in ids
    ):
        raise RuntimeError(f"public source returned an invalid PMID for {candidate_id!r}")
    if len(set(ids)) != len(ids):
        raise RuntimeError(f"public source repeated a PMID for {candidate_id!r}")
    return list(ids)


def fetch_records(request: SnapshotRequest, *, timeout: float = 30.0) -> tuple[dict[str, Any], ...]:
    """Fetch one page of public summaries per candidate, in request order."""

    records: list[dict[str, Any]] = []
    for candidate_id in request.candidate_ids:
        search = _get_json(
            PUBMED_SEARCH,
            {
                "db": "pubmed",
                "term": request.query_for(candidate_id),
                "retmax": str(request.records_per_candidate),
                "sort": "relevance",
            },
            timeout=timeout,
        )
        ids = _identifiers(search, candidate_id=candidate_id)
        time.sleep(_MIN_REQUEST_INTERVAL_S)
        if not ids:
            continue
        summary = _get_json(
            PUBMED_SUMMARY,
            {"db": "pubmed", "id": ",".join(ids)},
            timeout=timeout,
        )
        result = summary.get("result") if isinstance(summary, Mapping) else None
        if not isinstance(result, Mapping) or not result:
            raise RuntimeError(f"public source returned no summaries for {candidate_id!r}")
        for rank, pmid in enumerate(ids):
            entry = result.get(pmid)
            if not isinstance(entry, Mapping):
                raise RuntimeError(f"public source omitted a summary for PMID {pmid}")
            if entry.get("error") or entry.get("ERROR"):
                raise RuntimeError(f"public source failed to summarize PMID {pmid}")
            title = entry.get("title")
            if not isinstance(title, str) or not title.strip():
                raise RuntimeError(f"public source returned no title for PMID {pmid}")
            records.append(
                {
                    "record_id": f"PMID:{pmid}",
                    "candidate_id": candidate_id,
                    "evidence_kind": request.evidence_kind,
                    "title": title[:300],
                    "summary": _summary_text(entry, pmid=pmid),
                    "source_id": f"pubmed:{pmid}",
                    "source_url": PUBMED_ARTICLE_URL.format(pmid=pmid),
                    "published_at": str(entry.get("pubdate") or "") or None,
                    # Rank order is what the public source returned; it is provenance,
                    # not a biological effect size.
                    "retrieval_score": round(1.0 - rank / max(len(ids), 1), 6),
                }
            )
        time.sleep(_MIN_REQUEST_INTERVAL_S)
    return tuple(records)


def _summary_text(entry: Mapping[str, Any], *, pmid: str) -> str:
    journal = str(entry.get("fulljournalname") or entry.get("source") or "").strip()
    authors = entry.get("authors")
    first_author = ""
    if isinstance(authors, Sequence) and authors:
        head = authors[0]
        if isinstance(head, Mapping):
            first_author = str(head.get("name") or "").strip()
    parts = [part for part in (first_author, journal, str(entry.get("pubdate") or "")) if part]
    return "; ".join(parts) if parts else f"PubMed record {pmid}"


def to_jsonl(records: Iterable[Mapping[str, Any]]) -> bytes:
    """Serialize deterministically so the same fetch produces the same digest."""

    ordered = sorted(
        records,
        key=lambda record: (
            record["candidate_id"],
            record["evidence_kind"],
            -float(record["retrieval_score"]),
            record["record_id"],
        ),
    )
    lines = [
        json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
        for record in ordered
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_snapshot(
    request: SnapshotRequest, *, timeout: float = 30.0
) -> tuple[bytes, dict[str, str]]:
    records = fetch_records(request, timeout=timeout)
    if not records:
        raise EmptyCaptureUnsupported(EmptyCaptureUnsupported.code)
    payload = to_jsonl(records)
    return payload, {
        "provider": SNAPSHOT_PROVIDER,
        "snapshot_revision": SNAPSHOT_REVISION,
        "snapshot_digest": f"sha256:{hashlib.sha256(payload).hexdigest()}",
        "query_digest": request.query_digest,
    }


def build_snapshot_files(
    candidate_ids: Sequence[str], output: Path, *,
    records_per_candidate: int = 5, timeout: float = 30.0,
) -> dict[str, str]:
    """Capture evidence and persist the exact payload with its provenance."""
    payload, provenance = build_snapshot(
        SnapshotRequest(candidate_ids=tuple(candidate_ids),
            records_per_candidate=records_per_candidate),
        timeout=timeout,
    )
    output.write_bytes(payload)
    output.with_suffix(".provenance.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return provenance


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="append", required=True, dest="candidates")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--records-per-candidate", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    try:
        provenance = build_snapshot_files(args.candidates, args.out,
            records_per_candidate=args.records_per_candidate, timeout=args.timeout)
    except EmptyCaptureUnsupported as exc:
        print(json.dumps({"status": "unsupported", "error": {"code": exc.code}}), file=sys.stderr)
        return 2
    print(json.dumps(provenance, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover - operator entry point
    raise SystemExit(main())
