"""Native portable backups, export projections and explicit lifecycle admission."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
from contextlib import ExitStack
from pathlib import Path

from alphacore.sqlite_snapshot import coordinated_sqlite_snapshot
from alphacore.storage import FileLease, atomic_json, read_bytes

from alphadiana.results.paths import checked_result_file, relative_result_path
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict, public_record, rows
from alphadiana.results.review.storage import WorkspaceStore

BUNDLE_LIMIT = 64 * 1024 * 1024


def _sha(content):
    return hashlib.sha256(content).hexdigest()


class GovernanceWorkspace(WorkspaceStore):
    def __init__(
        self,
        results_dir,
        *,
        actor=None,
        identity_path=None,
        mask=None,
        snapshot_jobs=None,
    ):
        super().__init__(results_dir, actor=actor, mask=mask)
        self.identity_path = Path(identity_path) if identity_path else None
        self.snapshot_jobs = snapshot_jobs

    def doctor(self):
        with self._read() as db:
            integrity = db.execute("PRAGMA quick_check").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            pending = db.execute(
                "SELECT COUNT(*) FROM deliveries WHERE status IN ('sending','unknown')"
            ).fetchone()[0]
        return {
            "schema": "diana.native-doctor.v1",
            "database": "healthy" if integrity == "ok" else "error",
            "schema_version": version,
            "profile": "native",
            "offline": True,
            "node_runtime_required": False,
            "identity": "multi_user" if self.identity_path else "explicit_local",
            "pending_reconciliation": pending,
            "capabilities": {
                "native_rbac": "available" if self.identity_path else "local_only",
                "prompt_skill_assets": "available",
                "monitoring": "available",
                "otlp_engine": "not_used_by_native_profile",
                "postgres_clickhouse": "not_used_by_native_profile",
                "langfuse_enterprise": "not_enabled",
                "langfuse_gateway": "not_configured",
                "halo": "not_configured",
                "native_assistant": "explicit_budget_required",
                "topics": "not_qualified",
                "sso": "external_provider_required",
                "scim_org_instance_api": "not_enabled",
                "government_fips": "not_qualified",
                "external_s3_media": "not_configured",
            },
        }

    def export_cohort(
        self, *, run_ids, format="json", after=0, limit=100, watermark=None
    ):
        if (
            not isinstance(run_ids, list)
            or not 1 <= len(run_ids) <= 50
            or type(after) is not int
            or after < 0
            or type(limit) is not int
            or not 1 <= limit <= 1000
        ):
            raise ValueError("invalid bounded cohort export")
        exported, provenance = [], []
        total_bytes = 0
        for run in run_ids:
            content, records = rows(self.root, run)
            total_bytes += len(content)
            if total_bytes > BUNDLE_LIMIT or len(exported) + len(records) > 100000:
                raise ValueError(
                    "cohort exceeds the bounded 64 MiB/100000-observation profile"
                )
            provenance.append({"run_id": run, "sha256": _sha(content)})
            exported.extend(
                public_record(ref, record, detail=True, mask=self.mask)
                for ref, record in records
            )
        actual_watermark = contracts.digest(provenance)
        if (after and watermark is None) or (
            watermark is not None and watermark != actual_watermark
        ):
            raise ReviewConflict(
                "Export source/window changed; restart from the first page"
            )
        page = exported[after : after + limit]
        if format == "json":
            content = contracts.canonical(page)
        elif format == "csv":
            import csv
            import io

            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(
                [
                    "run_id",
                    "line",
                    "task_id",
                    "sample_index",
                    "score",
                    "score_status",
                    "problem",
                    "raw_output",
                ]
            )
            for row in page:
                writer.writerow(
                    [
                        row["source"]["run_id"],
                        row["source"]["line"],
                        row["task_id"],
                        row["sample_index"],
                        row["official_score"]["score"],
                        row["official_score"]["score_status"],
                        row["problem"],
                        row["raw_output"],
                    ]
                )
            content = buffer.getvalue()
        else:
            raise ValueError("cohort export supports json or csv")
        return {
            "schema": "diana.cohort-export.v1",
            "projection": "public",
            "format": format,
            "content": content,
            "sha256": _sha(content.encode()),
            "cursor": after + len(page) if after + len(page) < len(exported) else None,
            "count": len(page),
            "total": len(exported),
            "watermark": actual_watermark,
            "completeness": "selected_source_snapshot",
            "provenance": provenance,
        }

    def _declared_files(self, run_ids):
        files = {}
        total = 0

        def include(name, content):
            nonlocal total
            if name in files:
                if files[name] != content:
                    raise ReviewConflict("backup file changed during collection")
                return
            total += len(content)
            if total > BUNDLE_LIMIT or len(files) >= 10000:
                raise ValueError("backup exceeds the 64 MiB/10000-file profile")
            files[name] = content

        for run in run_ids:
            relative_result_path(run, label="run_id")
            content, records = rows(self.root, run)
            include(run + ".jsonl", content)
            manifest = checked_result_file(self.root, Path(run) / "run_manifest.json")
            if manifest.is_file():
                include(
                    str(manifest.relative_to(self.root)),
                    read_bytes(
                        self.root,
                        str(manifest.relative_to(self.root)),
                        limit=BUNDLE_LIMIT,
                    ),
                )
            for _, record in records:
                declared = (record.get("artifact_manifest") or {}).get("files", {})
                for key, ref in declared.items():
                    if not isinstance(ref, str):
                        raise TypeError(
                            "backup requires concrete declared artifact file references"
                        )
                    prefix = (
                        Path(run)
                        if key in {"logprobs_float", "logprobs_int16"}
                        else Path(run) / "artifacts"
                    )
                    name = (prefix / ref).as_posix()
                    include(name, read_bytes(self.root, name, limit=BUNDLE_LIMIT))
                for ref in record.get("task_attachments", {}).values():
                    name = (Path(run) / "artifacts" / ref["path"]).as_posix()
                    data = read_bytes(self.root, name, limit=BUNDLE_LIMIT)
                    if _sha(data) != ref["sha256"]:
                        raise ReviewConflict(
                            "required source input/media digest changed"
                        )
                    include(name, data)
            admissions = self.root / run / "attempt_admissions"
            if admissions.is_symlink():
                raise ValueError("attempt admissions must not use symbolic links")
            if admissions.is_dir():
                import re

                for path in admissions.iterdir():
                    if not re.fullmatch(r"[0-9a-f]{32}\.json", path.name):
                        raise ValueError("unexpected attempt-admission entry")
                    include(
                        path.relative_to(self.root).as_posix(),
                        read_bytes(
                            self.root,
                            path.relative_to(self.root).as_posix(),
                            limit=65536,
                        ),
                    )
        return files

    def backup_workspace(self, *, run_ids, request_id):
        if self.actor is not None:
            self.actor.require("private_export")
        if (
            not isinstance(run_ids, list)
            or len(run_ids) > 50
            or len(set(run_ids)) != len(run_ids)
        ):
            raise ValueError("backup requires at most 50 unique run IDs")
        destination = self.directory / "exports"
        destination.mkdir(exist_ok=True)
        identity = contracts.digest(
            {
                "subject": self.actor.subject if self.actor else "local",
                "request_id": request_id,
            }
        )
        target = checked_result_file(
            self.root, destination.relative_to(self.root) / f"{identity}.private.json"
        )
        if target.is_file():
            bundle = json.loads(
                read_bytes(
                    self.root,
                    str(target.relative_to(self.root)),
                    limit=BUNDLE_LIMIT * 2,
                )
            )
            if bundle["manifest"]["run_ids"] != run_ids:
                raise ReviewConflict(
                    "backup request_id already belongs to another selection"
                )
            return {
                "id": identity,
                "sha256": contracts.digest(bundle),
                "path": str(target.relative_to(self.root)),
                "projection": "private",
                "state": "completed",
            }
        with ExitStack() as resources:
            lease_dir = self.root / ".run-leases"
            lease_dir.mkdir(exist_ok=True)
            for run in sorted(run_ids):
                relative_result_path(run, label="run_id")
                lease = FileLease.acquire(
                    checked_result_file(self.root, Path(".run-leases") / f"{run}.lock")
                )
                resources.callback(lease.close)
            job_files = (
                resources.enter_context(self.snapshot_jobs(run_ids))
                if self.snapshot_jobs
                else {}
            )
            if not self.snapshot_jobs and (self.root / ".jobs.json").exists():
                raise ValueError(
                    "canonical JobManager snapshot is required; use the owning research service"
                )
            # The workspace cut includes every observation admission/receipt.
            # An active HTTP owner must settle before that cut is copied.
            resources.callback(
                FileLease.acquire(self.directory / "observation-admission.lock").close
            )
            with self._read() as db:
                streams = [
                    row[0]
                    for row in db.execute(
                        "SELECT DISTINCT id FROM objects WHERE kind='observation_stream' ORDER BY id"
                    )
                ]
            observation_locks = self.directory / "observation-leases"
            observation_locks.mkdir(exist_ok=True)
            for identity in streams:
                if not re.fullmatch(r"[0-9a-f]{32}", identity):
                    raise ValueError("Invalid observation stream in backup")
                resources.callback(
                    FileLease.acquire(observation_locks / (identity + ".lock")).close
                )
            sources = {"workspace.sqlite3": self.path}
            if self.identity_path:
                sources["identity.sqlite3"] = self.identity_path
            with coordinated_sqlite_snapshot(sources, limit=BUNDLE_LIMIT) as snapshots:
                files = self._declared_files(run_ids)
                retained_bytes = sum(map(len, files.values()))
                # The database cursor is authoritative. Copy only pages already
                # committed at this cut; an in-flight uncommitted page is rebuilt
                # at the same cursor after restore.
                with sqlite3.connect(snapshots["workspace.sqlite3"]) as snapshot:
                    exports = snapshot.execute(
                        "SELECT o.id,o.body FROM objects o JOIN "
                        "(SELECT id,MAX(version) v FROM objects WHERE kind='public_export' GROUP BY id) latest "
                        "ON o.id=latest.id AND o.version=latest.v WHERE o.kind='public_export'"
                    )
                    for export_id, body in exports:
                        if not re.fullmatch(r"[0-9a-f]{32}", export_id):
                            raise ValueError("invalid retained export identity")
                        for index, page in enumerate(json.loads(body)["pages"]):
                            if page["index"] != index:
                                raise ReviewConflict(
                                    "retained export page order changed"
                                )
                            name = f".research-workspace/public-exports/{export_id}/page-{index}.json"
                            data = read_bytes(self.root, name, limit=16 * 1024 * 1024)
                            if contracts.digest(json.loads(data)) != page["sha256"]:
                                raise ReviewConflict(
                                    "retained export page digest changed"
                                )
                            files[name] = data
                            retained_bytes += len(data)
                            if len(files) > 10000 or retained_bytes > BUNDLE_LIMIT:
                                raise ValueError(
                                    "retained export pages exceed the bounded backup profile"
                                )
                files.update(job_files)
                files.update(
                    {
                        ".native-backup/" + name: path.read_bytes()
                        for name, path in snapshots.items()
                    }
                )
                if sum(len(data) for data in files.values()) > BUNDLE_LIMIT:
                    raise ValueError(
                        "selected backup exceeds the 64 MiB bounded snapshot profile"
                    )
                with sqlite3.connect(snapshots["workspace.sqlite3"]) as snapshot:
                    cut = snapshot.execute(
                        "SELECT COALESCE(MAX(sequence),0) FROM events"
                    ).fetchone()[0]
                manifest = {
                    "schema": "diana.native-backup.v1",
                    "projection": "private",
                    "run_ids": run_ids,
                    "event_watermark": cut,
                    "completeness": "coordinated_selected_sources",
                    "digests": {name: _sha(data) for name, data in files.items()},
                }
                bundle = {
                    "manifest": manifest,
                    "files": {
                        name: base64.b64encode(data).decode()
                        for name, data in files.items()
                    },
                }
                atomic_json(target, bundle)
        return {
            "id": identity,
            "sha256": contracts.digest(bundle),
            "path": str(target.relative_to(self.root)),
            "projection": "private",
            "state": "completed",
        }

    def backup_bundle(self, *, backup_id):
        import re

        if not isinstance(backup_id, str) or not re.fullmatch(
            r"[0-9a-f]{64}", backup_id
        ):
            raise FileNotFoundError("backup is unavailable")
        content = read_bytes(
            self.root,
            f".research-workspace/exports/{backup_id}.private.json",
            limit=BUNDLE_LIMIT * 2,
        )
        return json.loads(content)

    @classmethod
    def restore_workspace(cls, bundle_path, destination, *, identity_destination=None):
        source = Path(bundle_path).resolve()
        bundle = json.loads(
            read_bytes(source.parent, source.name, limit=BUNDLE_LIMIT * 2)
        )
        if (
            not isinstance(bundle, dict)
            or set(bundle) != {"manifest", "files"}
            or bundle["manifest"].get("schema") != "diana.native-backup.v1"
            or bundle["manifest"].get("projection") != "private"
        ):
            raise ValueError("unsupported native backup")
        if set(bundle["files"]) != set(bundle["manifest"]["digests"]):
            raise ValueError("backup file/digest inventory differs")
        if ".native-backup/workspace.sqlite3" not in bundle["files"]:
            raise ValueError("backup is missing its authoritative workspace snapshot")
        selected_runs = bundle["manifest"].get("run_ids")
        if (
            not isinstance(selected_runs, list)
            or len(selected_runs) > 50
            or len(set(selected_runs)) != len(selected_runs)
            or len(bundle["files"]) > 10000
        ):
            raise ValueError("backup exceeds the selected-source profile")
        for run in selected_runs:
            relative_result_path(run, label="backup run_id")
            if run + ".jsonl" not in bundle["files"]:
                raise ValueError("backup is missing a declared selected source")
        decoded = {}
        for name, content in bundle["files"].items():
            relative_result_path(name, label="backup entry")
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts or "\\" in name:
                raise ValueError("backup entry escapes its destination")
            data = base64.b64decode(content, validate=True)
            if _sha(data) != bundle["manifest"]["digests"][name]:
                raise ReviewConflict("backup content digest changed")
            decoded[name] = data
        if sum(map(len, decoded.values())) > BUNDLE_LIMIT:
            raise ValueError("expanded backup exceeds profile limit")
        target = Path(destination).expanduser().resolve()
        if target.exists() and any(target.iterdir()):
            raise ValueError(
                "restore requires an empty new workspace; live state cannot be overwritten"
            )
        if (
            ".native-backup/identity.sqlite3" in decoded
            and identity_destination is None
        ):
            raise ValueError(
                "coordinated identity backup requires a separate empty identity destination"
            )
        identity_root = (
            Path(identity_destination).expanduser().resolve()
            if identity_destination
            else None
        )
        if identity_root and (
            identity_root == target
            or identity_root.is_relative_to(target)
            or target.is_relative_to(identity_root)
        ):
            raise ValueError(
                "workspace and identity restore destinations must be separate"
            )
        if identity_root and identity_root.exists() and any(identity_root.iterdir()):
            raise ValueError("identity restore requires an empty destination")
        target.mkdir(parents=True, exist_ok=True)
        for name, content in decoded.items():
            if name == ".native-backup/workspace.sqlite3":
                relative = Path(".research-workspace/review.sqlite3")
            elif name == ".native-backup/identity.sqlite3":
                identity_root.mkdir(parents=True, exist_ok=True)
                import os

                os.chmod(identity_root, 0o700)
                path = identity_root / "identity.sqlite3"
                path.write_bytes(content)
                path.chmod(0o600)
                continue
            else:
                relative = Path(name)
            path = checked_result_file(target, relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            path.chmod(0o600)
        restored = cls(
            target,
            identity_path=identity_root / "identity.sqlite3" if identity_root else None,
        )
        if restored.doctor()["database"] != "healthy":
            raise ValueError("restored database failed integrity verification")
        return {
            "state": "restored",
            "event_watermark": bundle["manifest"]["event_watermark"],
            "run_ids": bundle["manifest"]["run_ids"],
            "identity_root_rebinding": "required"
            if identity_root
            else "not_applicable",
        }

    def retention_preview(self, *, run_ids):
        from alphadiana.services.research.evaluation_lifecycle import (
            retention_dependencies,
        )
        from alphadiana.services.research.indexing import ObservationIndex
        from alphadiana.services.research.media import MediaWorkspace
        from alphadiana.services.research.observation_queue import ObservationQueue

        if (
            not isinstance(run_ids, list)
            or not 1 <= len(run_ids) <= 50
            or len(set(run_ids)) != len(run_ids)
        ):
            raise ValueError("retention preview requires 1–50 unique runs")
        files = self._declared_files(run_ids)
        blockers, stale = [], []
        with self._read() as db:
            derived_index = ObservationIndex.retention_objects(db, run_ids)
            derived_media = MediaWorkspace.retention_objects(db, run_ids)
            remote = ObservationQueue.retention_state(db, run_ids)
            blockers.extend(remote["blockers"])
            evaluation_dependencies, evaluation_blockers = retention_dependencies(
                db, run_ids
            )
            blockers.extend(evaluation_blockers)
            for row in db.execute(
                "SELECT o.kind,o.id,o.body FROM objects o JOIN "
                "(SELECT kind,id,MAX(version) v FROM objects WHERE kind IN ('public_export','export_publication','export_schedule') GROUP BY kind,id) latest "
                "ON o.kind=latest.kind AND o.id=latest.id AND o.version=latest.v"
            ):
                body = json.loads(row["body"])
                if row["kind"] == "export_publication":
                    exported = self._object(db, "public_export", body["export_id"])[
                        "content"
                    ]
                    affected = set(run_ids).intersection(exported["run_ids"])
                    active = body["status"] not in {"completed", "cancelled"}
                else:
                    affected = set(run_ids).intersection(body["run_ids"])
                    active = (
                        body["enabled"]
                        if row["kind"] == "export_schedule"
                        else body["status"] not in {"completed", "cancelled", "failed"}
                    )
                if affected and active:
                    blockers.append(
                        {
                            "kind": row["kind"],
                            "id": row["id"],
                            "reason": "cancel or disable this active export dependency before deletion",
                        }
                    )
            for row in db.execute(
                "SELECT queue_id,position,source,accepted_id FROM items"
            ):
                if (
                    json.loads(row["source"])["run_id"] in run_ids
                    and not row["accepted_id"]
                ):
                    stale.append(
                        {"queue_id": row["queue_id"], "position": row["position"]}
                    )
            for row in db.execute("SELECT id,body FROM freezes"):
                frozen = json.loads(row["body"])
                for case in frozen["cases"]:
                    if (case.get("source") or {}).get("run_id") in run_ids and case[
                        "scorer_name"
                    ] not in {"numeric", "integer", "exact_match", "prepared_answer"}:
                        blockers.append(
                            {
                                "freeze_id": row["id"],
                                "case_id": case["id"],
                                "reason": "environment/scorer restoration requires its owning integration",
                            }
                        )
        if stale:
            blockers.append({"reason": "pending source-linked reviews", "items": stale})
        preview = {
            "schema": "diana.retention-preview.v1",
            "run_ids": run_ids,
            "files": {name: _sha(data) for name, data in files.items()},
            "bytes": sum(map(len, files.values())),
            "blockers": blockers,
            "frozen_input_policy": "materialized_inputs_retained",
            "automatic_deletion": False,
            "derived_index": derived_index,
            "derived_media": derived_media,
            "evaluation_dependencies": evaluation_dependencies,
            "derived_observations": remote["objects"],
            "observation_streams": remote["streams"],
        }
        return {**preview, "sha256": contracts.digest(preview)}

    def apply_retention(self, *, preview, confirm, request_id):
        if self.actor is not None:
            self.actor.require("retain")
        if (
            confirm is not True
            or not isinstance(preview, dict)
            or "sha256" not in preview
        ):
            raise ValueError("retention requires an explicit confirmed preview")
        previous = {k: v for k, v in preview.items() if k != "sha256"}
        if contracts.digest(previous) != preview["sha256"] or preview["blockers"]:
            raise ValueError(
                "retention preview is invalid or has unresolved dependencies"
            )
        with ExitStack() as resources:
            for run in sorted(preview["run_ids"]):
                lock = checked_result_file(
                    self.root, Path(".run-leases") / f"{run}.lock"
                )
                lock.parent.mkdir(parents=True, exist_ok=True)
                lease = FileLease.acquire(lock)
                resources.callback(lease.close)
            observation_locks = self.directory / "observation-leases"
            observation_locks.mkdir(exist_ok=True)
            for identity in sorted(preview.get("observation_streams", [])):
                if not isinstance(identity, str) or not re.fullmatch(
                    r"[0-9a-f]{32}", identity
                ):
                    raise ValueError("Invalid observation stream in retention preview")
                resources.callback(
                    FileLease.acquire(observation_locks / (identity + ".lock")).close
                )
            payload = {"operation": "retention", "preview": preview["sha256"]}
            receipt = self.retained_receipt(request_id, payload)
            if receipt is None:
                current = self.retention_preview(run_ids=preview["run_ids"])
                if current["sha256"] != preview["sha256"]:
                    raise ReviewConflict("retention impact changed; preview again")
            else:
                with self._read() as db:
                    states = [
                        self._object(db, "tombstone", run)["content"]["state"]
                        for run in preview["run_ids"]
                    ]
                if all(state == "deleted" for state in states):
                    return {**receipt, "state": "deleted", "frozen_inputs": "retained"}

            def action(db):
                from alphadiana.services.research.evaluation_lifecycle import (
                    retention_dependencies,
                )
                from alphadiana.services.research.indexing import ObservationIndex
                from alphadiana.services.research.media import MediaWorkspace
                from alphadiana.services.research.observation_queue import (
                    ObservationQueue,
                )

                dependencies, blockers = retention_dependencies(db, preview["run_ids"])
                if blockers or dependencies != preview.get(
                    "evaluation_dependencies", []
                ):
                    raise ReviewConflict(
                        "Evaluation dependencies changed; preview retention again"
                    )
                derived = ObservationIndex.retention_objects(db, preview["run_ids"])
                media = MediaWorkspace.retention_objects(db, preview["run_ids"])
                if media != preview.get("derived_media", []):
                    raise ReviewConflict("Media changed; preview retention again")
                if derived != preview.get("derived_index", []):
                    raise ReviewConflict(
                        "Derived index changed; preview retention again"
                    )
                remote = ObservationQueue.retention_state(db, preview["run_ids"])
                if remote["blockers"] or remote["objects"] != preview.get(
                    "derived_observations", []
                ):
                    raise ReviewConflict(
                        "Remote observation dependencies changed; preview retention again"
                    )
                for run in preview["run_ids"]:
                    row = db.execute(
                        "SELECT MAX(version) FROM objects WHERE kind='tombstone' AND id=?",
                        (run,),
                    ).fetchone()
                    self._save_object(
                        db,
                        "tombstone",
                        run,
                        row[0] or 0,
                        {"state": "deleting", "preview_sha256": preview["sha256"]},
                    )
                for item in [*derived, *media, *remote["objects"]]:
                    db.execute(
                        "DELETE FROM objects WHERE kind=? AND id=? AND version=?",
                        (item["kind"], item["id"], item["version"]),
                    )
                return {"run_ids": preview["run_ids"], "state": "deletion_admitted"}

            result = self._write(request_id, payload, action)
            for name, expected in preview["files"].items():
                path = checked_result_file(self.root, Path(name))
                if path.exists():
                    content = read_bytes(self.root, name, limit=BUNDLE_LIMIT)
                    if _sha(content) != expected:
                        raise ReviewConflict(
                            "source changed after deletion admission; tombstone remains for reconciliation"
                        )
                    path.unlink()
            with self._read() as db:
                db.execute("BEGIN IMMEDIATE")
                for run in preview["run_ids"]:
                    last = self._object(db, "tombstone", run)
                    self._save_object(
                        db,
                        "tombstone",
                        run,
                        last["version"],
                        {"state": "deleted", "preview_sha256": preview["sha256"]},
                    )
                db.commit()
            return {**result, "state": "deleted", "frozen_inputs": "retained"}
