"""Reopenable run evidence and append-only, provenance-linked rescoring."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from alphacore.hashing import file_sha256

from alphadiana.results.store import ResultStore
from alphadiana.results.status import (
    infer_score_status,
    normalize_legacy_timeout_zero_record,
)
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse


ARTIFACT_LOCATION_METADATA = frozenset({"gateway_log_source", "bridge_log_source", "workspace_root", "artifact_root"})


WORKFLOW_SIDECARS = (".workflow-usage.json", ".agent-sessions.json", ".provider-capture.json")


@dataclass(frozen=True)
class Artifacts:
    """A result JSONL and its adjacent, existing ResultStore evidence directory."""

    path: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path).expanduser().resolve())
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        if self.path.suffix != ".jsonl":
            raise ValueError("Artifacts must point to a result .jsonl file")

    @property
    def store(self) -> ResultStore:
        return ResultStore(str(self.path.parent), self.path.stem)

    def provenance_path(self, path: Path) -> Path:
        """Return the retained source name for a possibly projected input file."""
        return path

    def records(self, *, latest: bool = True) -> list[dict[str, Any]]:
        """Latest means last persisted attempt, never preferentially successful."""
        records = []
        declared = self.manifest().get("score_contract")
        with self.path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    if not isinstance(record, dict) or "task_id" not in record:
                        raise ValueError("record must be an object with task_id")
                    if (
                        isinstance(declared, dict)
                        and declared.get("kind") == "continuous"
                    ):
                        record = {"score_contract": declared, **record}
                    record = normalize_legacy_timeout_zero_record(record)
                    record["score_status"] = infer_score_status(record)
                except (ValueError, TypeError) as exc:
                    raise ValueError(
                        f"Invalid artifact record {self.path}:{line_number}: {exc}"
                    ) from exc
                records.append(record)
        if not latest:
            return records
        from alphadiana.results.statistics import latest_samples

        return latest_samples(records)

    def artifact_root(self, record: dict[str, Any]) -> Path:
        """Locate retained sidecars, including rescored runs in another directory."""
        return Path(record.get("artifact_origin", self.store.artifacts_dir)).resolve()

    def file(self, record: dict[str, Any], key: str) -> Path | None:
        """Resolve a declared sidecar using the ResultStore reference namespace.

        Logprob files are relative to the run directory; other manifest files
        are relative to its artifacts directory. Missing declarations return None;
        declared but missing files raise so damaged evidence cannot look complete.
        """
        reference = (record.get("artifact_manifest") or {}).get("files", {}).get(key)
        if reference is None:
            return None
        if isinstance(reference, dict):
            if reference.get("access") != "read_only_post_run":
                raise ValueError("Structured artifact must be declared read-only")
            digest, size = reference.get("sha256"), reference.get("bytes")
            if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
                or type(size) is not int or size < 0
                or not isinstance(reference.get("path"), str)):
                raise ValueError("Structured artifact has no complete content identity")
            declared = Path(reference["path"])
            if not declared.is_absolute():
                raise ValueError("Read-only native artifact must declare its original absolute path")
            # Relocated evidence is accepted only from this run's content-addressed
            # retained directory and must still match the original native hash.
            retained = self.artifact_root(record) / "retained" / digest / declared.name
            path = declared if declared.is_file() else retained
            raw = path.read_bytes()
            if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"Read-only artifact content changed: {key}")
            return path
        if not isinstance(reference, str):
            raise TypeError(f"Artifact {key!r} is not a file reference")
        root = self.artifact_root(record)
        if key in {"logprobs_float", "logprobs_int16"}:
            root = root.parent
        relative = Path(reference)
        path = (root / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(root):
            raise ValueError(f"Artifact reference escapes its directory: {key}")
        if not path.is_file():
            raise FileNotFoundError(path)
        return path

    def task(self, record: dict[str, Any]) -> BenchmarkTask:
        attachments = {}
        root = self.artifact_root(record)
        for name, reference in record.get("task_attachments", {}).items():
            path = (root / reference["path"]).resolve()
            if not path.is_relative_to(root):
                raise ValueError("Attachment reference escapes its artifact directory")
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != reference["sha256"]:
                raise ValueError(f"Attachment content changed: {name}")
            attachments[name] = content
        return BenchmarkTask(
            record["task_id"],
            record["problem"],
            deepcopy(record.get("ground_truth")),
            deepcopy(record.get("task_metadata", {})),
            attachments,
        )

    def manifest(self) -> dict[str, Any]:
        return self.store.load_manifest()

    def campaign_binding(self) -> bytes | None:
        """Read the existing private campaign admission beside this result."""
        from alphacore.storage import read_bytes

        try:
            return read_bytes(
                self.path.parent,
                f"{self.path.stem}/campaign_binding.json",
                limit=1024 * 1024,
            )
        except FileNotFoundError:
            return None

    def workspace_file(self, record: dict, name: str) -> Path | None:
        """Resolve a retained workspace file within its declared task attempt."""
        manifest = record.get("artifact_manifest") or {}
        reference = (manifest.get("files", {}).get("workspace_files") or {}).get(name)
        if reference is None:
            return None
        projected = {
            **record,
            "artifact_manifest": {"files": {"workspace_file": reference}},
        }
        path = self.file(projected, "workspace_file")
        local = manifest.get("local_artifact_root")
        if not local:
            raise ValueError("Workspace evidence has no task attempt root")
        root = self.artifact_root(record)
        attempt = (root / local).resolve()
        if not attempt.is_relative_to(root) or not path.is_relative_to(attempt):
            raise ValueError("Workspace reference escapes its task attempt")
        return path

    def provenance_paths(self, value):
        """Keep source references stable when analysis uses disposable evidence."""
        if isinstance(value, list):
            return [self.provenance_paths(item) for item in value]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key in {"path", "execution_origin"} and isinstance(item, str):
                    original = self.provenance_path(Path(item))
                    result[key] = str(original) if original != Path(item) else item
                else:
                    result[key] = self.provenance_paths(item)
            return result
        return value

    def result_digest(self) -> str:
        """Digest of the admitted original result bytes."""
        return file_sha256(self.path)

    def observation_source(self, record):
        """Resolve evidence to its verified execution when a score is replaced."""
        if not record.get("rescoring"):
            return self
        source = self
        visited = set()
        while True:
            if source.path in visited:
                raise ValueError("Cycle in rescoring provenance")
            visited.add(source.path)
            parent = source.rescore_source()
            if parent is None:
                return source
            source = parent

    def sidecar(self, suffix: str) -> Path | None:
        """Locate an optional result-bound observation sidecar."""
        if suffix not in WORKFLOW_SIDECARS:
            raise ValueError("Unsupported workflow sidecar")
        path = self.path.with_suffix(suffix)
        return path if path.is_file() else None

    def rescore_source(self) -> Artifacts | None:
        """Verify the execution source before following a rescoring chain."""
        manifest = self.manifest()
        origin = manifest.get("rescored_from")
        if not origin:
            return None
        source = Artifacts(Path(origin))
        if source.result_digest() != manifest.get("source_sha256"):
            raise ValueError("Rescoring source digest mismatch")
        return source

    def execution_history(self) -> list[dict]:
        """Retain failed attempts across rescoring; verify source provenance."""

        def read(source, visited):
            if source.path in visited:
                raise ValueError("Cycle in rescoring provenance")
            visited = {*visited, source.path}
            records = source.records(latest=False)
            manifest = source.manifest()
            origin = manifest.get("rescored_from")
            if not origin:
                return [dict(row, execution_origin=str(source.provenance_path(source.path))) for row in records]
            original = source.rescore_source()
            history = [
                dict(r, artifact_origin=str(original.artifact_root(r)))
                for r in read(original, visited)
            ]
            for row in records:
                key = (row["task_id"], row.get("sample_index", 0))
                candidates = [
                    i
                    for i, r in enumerate(history)
                    if (r["task_id"], r.get("sample_index", 0)) == key
                ]
                if not candidates or not row.get("rescoring"):
                    raise ValueError("Rescored record has no original execution")
                # rescore() evaluates the last persisted sample, retaining its
                # execution identity and resources. Replace that judgment only.
                index = candidates[-1]
                updated = dict(history[index])
                for field in (
                    "correct",
                    "score",
                    "rationale",
                    "score_status",
                    "score_metadata",
                    "scorer_name",
                    "rescoring",
                    "error",
                ):
                    if field in row:
                        updated[field] = row[field]
                    else:
                        updated.pop(field, None)
                history[index] = updated
            return history

        return read(self, set())

    def information_flow(self, record: dict, *, adapter=None) -> dict:
        """Reconstruct a graph offline; an adapter consumes saved evidence only."""
        from alphadiana.results.information_flow import build_information_flow

        evidence, error = {}, None
        try:
            path = self.file(record, "workflow_evidence")
            if path is not None:
                evidence = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(evidence, dict) or evidence.get("schema_version") != 1:
                    raise ValueError("Unsupported workflow evidence schema")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            evidence = {}
            error = f"evidence_unavailable: {type(exc).__name__}: {exc}"
        from alphadiana.results.provider_capture import read_capture

        try:
            capture = read_capture(self, record)
            if capture is not None:
                evidence = {**evidence, "provider_capture": capture}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            error = f"provider_capture_unavailable: {type(exc).__name__}: {exc}"
        if adapter is None and record.get("agent_name") == "sweagent":
            from alphadiana.results.sweagent import native_events, read_control

            adapter = native_events
            try:
                control = read_control(self, record)
                if control is not None:
                    evidence = {**evidence, "sweagent_control": control}
            except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
                error = f"native_evidence_unavailable: {type(exc).__name__}: {exc}"
        if adapter is None and record.get("agent_name") == "terminal_bench2_openclaw":
            from alphadiana.harness.openclaw.archived_task_evidence import (
                native_events,
                read_session,
            )

            try:
                session = read_session(self, record)
                if session is not None:
                    rows, provenance = session
                    evidence = {
                        **evidence,
                        "openclaw_native": rows,
                        "openclaw_provenance": provenance,
                    }
                    adapter = native_events
            except (OSError, ValueError, TypeError, KeyError) as exc:
                error = f"native_evidence_unavailable: {type(exc).__name__}: {exc}"
        if adapter is None and record.get("agent_name") == "opencode":
            from alphadiana.harness.opencode.agent_session_evidence import (
                native_events,
                read_sessions,
            )

            try:
                native = read_sessions(self, record)
                if native is not None:
                    bundle, provenance = native
                    evidence = {**evidence, "opencode_agent_sessions": bundle, "opencode_agent_provenance": provenance}
                    adapter = native_events
            except (OSError, ValueError, TypeError, KeyError) as exc:
                error = f"native_agent_evidence_unavailable: {type(exc).__name__}: {exc}"
        if adapter is None and record.get("agent_name") in {"opencode", "terminal_bench2_opencode"}:
            from alphadiana.harness.opencode.event_evidence import native_events, read_session

            try:
                session = read_session(self, record)
                if session is not None:
                    rows, provenance = session
                    if provenance.get("missing"):
                        raise ValueError(provenance["missing"])
                    evidence = {
                        **evidence,
                        "opencode_native": rows,
                        "opencode_provenance": provenance,
                    }
                    adapter = native_events
            except (OSError, ValueError, TypeError, KeyError) as exc:
                error = f"native_evidence_unavailable: {type(exc).__name__}: {exc}"
        if adapter is None and record.get("agent_name") == "terminus2":
            from alphadiana.harness.terminus2.harbor_evidence import native_events, read_trajectory

            try:
                native = read_trajectory(self, record)
                if native is not None:
                    trajectory, provenance = native
                    evidence = {
                        **evidence,
                        "harbor_native": trajectory,
                        "harbor_provenance": provenance,
                    }
                    adapter = native_events
            except (OSError, ValueError, TypeError, KeyError) as exc:
                error = f"native_evidence_unavailable: {type(exc).__name__}: {exc}"
        if adapter is None and record.get("agent_name") == "terminal_bench2_pi_harbor":
            from alphadiana.harness.pi.harbor_evidence import native_events, read_trace

            try:
                native = read_trace(record, self)
                if native is not None:
                    rows, provenance = native
                    evidence = {
                        **evidence,
                        "pi_native": rows,
                        "pi_provenance": provenance,
                    }
                    adapter = native_events
            except (OSError, ValueError, TypeError, KeyError) as exc:
                error = f"native_evidence_unavailable: {type(exc).__name__}: {exc}"
        graph = build_information_flow(record, evidence, adapter=adapter)
        if error:
            graph["coverage"]["diagnostics"].append(error)
        graph["identity"]["result_sha256"] = self.result_digest()
        return self.provenance_paths(graph)


    def rescore(
        self,
        scorer,
        *,
        output: str | Path | None = None,
        allow_environment: bool = False,
    ) -> Artifacts:
        """Create a separate score history without rerunning the solver.

        Environment restoration belongs to the scorer's ``rescore`` contract.
        It must be explicitly opted into; cached rewards are never fresh verifier
        evidence. Existing source files and original judgments are not changed.
        """
        from alphadiana.scorer.base import ScorerSpec
        from alphadiana.scorer.base import Scorer
        from alphadiana.scorer.registry import ScorerRegistry, load_builtin_scorers

        if isinstance(scorer, ScorerSpec):
            load_builtin_scorers()
            implementation = ScorerRegistry.get(scorer.name)()
            implementation.setup(scorer.config)
        elif isinstance(scorer, Scorer):
            implementation = scorer
        else:
            raise TypeError("scorer must be a ScorerSpec or Scorer implementation")
        if implementation.requires_environment and not allow_environment:
            raise ValueError(
                "This scorer restores an environment; set allow_environment=True"
            )
        destination = (
            Path(output)
            if output
            else self.path.with_name(
                f"{self.path.stem}-rescore-{uuid4().hex[:12]}.jsonl"
            )
        )
        destination = destination.expanduser().resolve()
        if destination.suffix != ".jsonl":
            raise ValueError("Rescore output must end in .jsonl")
        if destination.exists():
            raise FileExistsError(destination)
        source_digest = file_sha256(self.path)
        results = []
        for record in self.records():
            task = self.task(record)
            response_data = {
                f.name: deepcopy(record[f.name])
                for f in fields(AgentResponse)
                if f.name in record and f.name != "answer"
            }
            response = AgentResponse(
                answer=deepcopy(record.get("predicted")), **response_data
            )
            judgment = implementation.rescore(task, response, artifacts=self)
            derived = dict(record)
            derived["artifact_origin"] = str(self.artifact_root(record))
            derived.update(
                correct=judgment.correct,
                score=judgment.score,
                rationale=judgment.rationale,
                score_metadata=judgment.metadata,
                scorer_name=implementation.name,
            )
            derived.pop("score_contract", None)
            contract = implementation.score_contract()
            if contract.get("kind") == "continuous":
                derived["score_contract"] = contract
            derived["rescoring"] = {
                "source": str(self.path),
                "source_sha256": source_digest,
                "source_timestamp": record.get("timestamp"),
                "original_score": record.get("score"),
                "original_scorer": record.get("scorer_name"),
                "original_score_status": record.get("score_status"),
                "original_score_metadata": record.get("score_metadata"),
                "original_error": deepcopy(record.get("error")),
                "scorer_predicted": judgment.predicted,
                "environment_allowed": allow_environment,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            # The new judgment supersedes a scoring error, not a solver failure.
            # Classify the error itself: solver metadata may mask its score status.
            if infer_score_status({"error": record.get("error")}) == "scorer_error":
                derived.pop("error", None)
            derived.pop("score_status", None)
            derived["score_status"] = infer_score_status(derived)
            results.append(derived)
        if not results:
            raise ValueError("Cannot rescore an empty run")
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation avoids clobbering concurrent rescoring or original runs.
        with destination.open("x", encoding="utf-8") as stream:
            for result in results:
                stream.write(
                    json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n"
                )
        derived_artifacts = Artifacts(destination)
        manifest = self.manifest()
        manifest.update(
            scorer_name=implementation.name,
            rescored_from=str(self.path),
            source_sha256=source_digest,
        )
        manifest.pop("score_contract", None)
        if implementation.score_contract().get("kind") == "continuous":
            manifest["score_contract"] = implementation.score_contract()
        derived_artifacts.store.save_manifest(manifest)
        return derived_artifacts
