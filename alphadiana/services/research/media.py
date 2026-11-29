"""On-demand, source-bound media; remote references never cause network reads."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime, timezone

from alphacore.storage import read_bytes

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import public_record, resolve
from alphadiana.results.review.storage import WorkspaceStore

LIMIT = 4 * 1024 * 1024


def media_type(raw):
    for signature, mime in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
        (b"OggS", "audio/ogg"),
        (b"ID3", "audio/mpeg"),
        (b"\x1aE\xdf\xa3", "video/webm"),
    ):
        if raw.startswith(signature):
            return mime
    if raw.startswith(b"RIFF") and raw[8:12] in {b"WAVE", b"WEBP"}:
        return "audio/wav" if raw[8:12] == b"WAVE" else "image/webp"
    if len(raw) >= 12 and raw[4:8] == b"ftyp":
        return "video/mp4"
    return "application/octet-stream"


class MediaWorkspace(WorkspaceStore):
    def _references(self, source):
        record = resolve(self.root, source)
        result, clipped = [], False
        attachments = record.get("task_attachments") or {}
        if not isinstance(attachments, dict) or len(attachments) > 1000:
            raise ValueError("Media requires a bounded attachment manifest")
        for name, ref in attachments.items():
            result.append(("task_input", name, ref))
        public = public_record(source, record, detail=True, mask=self.mask)

        def visit(value, path=(), depth=0):
            nonlocal clipped
            if depth > 64 or len(result) >= 1000:
                clipped = True
                return
            if isinstance(value, dict):
                for key, item in value.items():
                    visit(item, (*path, key), depth + 1)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    visit(item, (*path, index), depth + 1)
            elif isinstance(value, str) and value.startswith(
                ("data:", "https://", "http://")
            ):
                result.append(("captured_reference", list(path), {"url": value}))

        visit(public)
        with self._read() as db:
            uploaded = db.execute(
                "SELECT id,json_extract(body,'$.name') name,json_extract(body,'$.sha256') sha256 "
                "FROM objects WHERE kind='media_upload' AND json_extract(body,'$.source.run_id')=? "
                "AND json_extract(body,'$.source.line')=? AND json_extract(body,'$.source.sha256')=? ORDER BY id LIMIT 1001",
                (source["run_id"], source["line"], source["sha256"]),
            ).fetchall()
            if len(uploaded) + len(result) > 1000:
                raise ValueError("Selected source exceeds 1000 media references")
            for row in uploaded:
                result.append(
                    (
                        "uploaded_supplement",
                        row["name"],
                        {"upload_id": row["id"], "sha256": row["sha256"]},
                    )
                )
        return [
            (contracts.digest([source, kind, name, ref]), kind, name, ref)
            for kind, name, ref in result
        ], clipped

    def _content(self, source, kind, ref):
        if not isinstance(ref, dict):
            return {"state": "invalid_reference"}, None
        if ref.get("expires_at"):
            if not isinstance(ref["expires_at"], str):
                return {"state": "invalid_reference"}, None
            try:
                expires = datetime.fromisoformat(
                    ref["expires_at"].replace("Z", "+00:00")
                )
                if expires.tzinfo is None:
                    return {"state": "invalid_reference"}, None
                if expires.astimezone(timezone.utc) <= datetime.now(timezone.utc):
                    return {"state": "expired"}, None
            except (TypeError, ValueError):
                return {"state": "invalid_reference"}, None
        try:
            if kind == "uploaded_supplement":
                with self._read() as db:
                    content = self._object(db, "media_upload", ref["upload_id"])[
                        "content"
                    ]
                if content["source"] != source:
                    return {"state": "unavailable"}, None
                raw = base64.b64decode(content["data_base64"], validate=True)
            elif "url" in ref:
                url = ref["url"]
                if not isinstance(url, str) or not url.startswith("data:"):
                    return {"state": "remote_not_fetched"}, None
                header, encoded = url.split(",", 1)
                if (
                    not re.fullmatch(r"data:[a-zA-Z0-9.+/-]+;base64", header)
                    or len(encoded) > (LIMIT + 2) // 3 * 4
                ):
                    return {"state": "unsupported_or_oversized"}, None
                raw = base64.b64decode(encoded, validate=True)
            else:
                raw = read_bytes(
                    self.root / source["run_id"] / "artifacts", ref["path"], limit=LIMIT
                )
            if len(raw) > LIMIT:
                return {"state": "oversized", "limit_bytes": LIMIT}, None
        except FileNotFoundError:
            return {"state": "missing"}, None
        except (ValueError, TypeError, KeyError, PermissionError, OSError):
            return {"state": "unavailable"}, None
        digest = hashlib.sha256(raw).hexdigest()
        if "url" not in ref and digest != ref.get("sha256"):
            return {"state": "digest_mismatch"}, None
        mime = media_type(raw)
        return {
            "state": "available",
            "sha256": digest,
            "bytes": len(raw),
            "mime": mime,
            "preview": mime != "application/octet-stream",
        }, raw

    def media(self, *, source):
        items = []
        references, clipped = self._references(source)
        for identity, kind, name, ref in references:
            status = {"state": "load_required"}
            if (
                isinstance(ref, dict)
                and isinstance(ref.get("url"), str)
                and not ref["url"].startswith("data:")
            ):
                status = {"state": "remote_not_fetched"}
            items.append(
                {"id": identity, "kind": kind, "name": self.mask(name), **status}
            )
        resolve(self.root, source)
        return {
            "source": source,
            "items": items,
            "network_reads": 0,
            "reference_coverage": "partial; 1000-reference/depth-64 admission"
            if clipped
            else "complete_public_projection",
            "limit_bytes": LIMIT,
        }

    def read_media(self, *, source, media_id):
        reference = next(
            (row for row in self._references(source)[0] if row[0] == media_id), None
        )
        if reference is None:
            raise FileNotFoundError("Media does not belong to the selected source")
        _, kind, name, ref = reference
        status, raw = self._content(source, kind, ref)
        resolve(self.root, source)
        return {
            "source": source,
            "id": media_id,
            "name": self.mask(name),
            **status,
            **(
                {"data_base64": base64.b64encode(raw).decode()}
                if raw is not None
                else {}
            ),
        }

    def upload_media(self, *, source, name, data_base64, request_id):
        contracts.text(name, "media name")
        if not isinstance(data_base64, str) or len(data_base64) > (LIMIT + 2) // 3 * 4:
            raise ValueError("Uploaded media exceeds 4 MiB")
        raw = base64.b64decode(data_base64, validate=True)
        if len(raw) > LIMIT:
            raise ValueError("Uploaded media exceeds 4 MiB")
        content = {
            "source": source,
            "name": self.mask(name),
            "data_base64": data_base64,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "kind": "uploaded_supplement",
        }
        identity = contracts.digest(content)

        def action(db):
            resolve(self.root, source)
            existing = db.execute(
                "SELECT 1 FROM objects WHERE kind='media_upload' AND id=?", (identity,)
            ).fetchone()
            if not existing:
                retained = db.execute(
                    "SELECT COALESCE(SUM(length(json_extract(body,'$.data_base64'))),0) FROM objects WHERE kind='media_upload'"
                ).fetchone()[0]
                if retained + len(data_base64) > 64 * 1024 * 1024:
                    raise ValueError(
                        "Uploaded media exceeds the workspace's 64 MiB encoded admission"
                    )
                self._save_object(db, "media_upload", identity, 0, content)
            return {
                "id": identity,
                "sha256": content["sha256"],
                "kind": "uploaded_supplement",
            }

        return self._write(
            request_id,
            {"operation": "media.upload", "source": source, "content_sha256": identity},
            action,
        )

    @staticmethod
    def retention_objects(db, run_ids):
        return [
            {
                "kind": "media_upload",
                "id": row["id"],
                "version": row["version"],
                "sha256": hashlib.sha256(row["body"].encode()).hexdigest(),
            }
            for row in db.execute(
                "SELECT id,version,body FROM objects WHERE kind='media_upload' ORDER BY id,version"
            )
            if json.loads(row["body"])["source"]["run_id"] in run_ids
        ]
