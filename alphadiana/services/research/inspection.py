"""Bind existing workflow readers to one source row and bounded workspace files."""

from __future__ import annotations

from alphadiana.measurement.contracts import public_solver_content
from alphadiana.results.review.contracts import canonical
from alphadiana.results.review.evidence import resolve
from alphadiana.results.store import _redact_for_persistence
from alphadiana.services.research.evidence import workspace_artifacts


class WorkflowInspection:
    def __init__(self, root, *, mask):
        self.root, self.mask = root, mask

    def report(self, *, source):
        graph = self.graph(source=source)
        return {
            "source": graph["source"],
            "identity": graph["identity"],
            "report": graph.get("inspection"),
            "coverage": graph["coverage"],
        }

    def graph(self, *, source):
        record = resolve(self.root, source)
        with workspace_artifacts(self.root, source["run_id"]) as artifacts:
            graph = artifacts.information_flow(record)
        resolve(self.root, source)
        graph["source"] = source
        graph["identity"]["source_sha256"] = source["sha256"]
        projected = public_solver_content(graph)
        # Graph labels describe events; protected payload fields stay removed.
        for before, after in zip(graph["nodes"], projected["nodes"]):
            after["label"] = before["label"]
        projected = self.mask(_redact_for_persistence(projected))
        projected["projection"] = {
            "policy": "diana.persistence-mask.v1",
            "masked": canonical(projected) != canonical(graph),
        }
        return projected
