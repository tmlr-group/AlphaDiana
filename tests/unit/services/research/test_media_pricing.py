"""Source-bound media/payload boundaries and frozen canonical cost estimates."""

import base64
import hashlib
import json
from copy import deepcopy

import pytest

from alphadiana.results.review.evidence import ReviewConflict, rows
from alphadiana.services.research.governance import GovernanceWorkspace
from alphadiana.services.research.media import MediaWorkspace
from alphadiana.services.research.payloads import PayloadReader
from alphadiana.services.research.pricing import PriceWorkspace, estimate_request


def fixture(tmp_path):
    content = b"\x89PNG\r\n\x1a\n" + b"constructed"
    root = tmp_path / "saved" / "artifacts"
    root.mkdir(parents=True)
    (root / "input.png").write_bytes(content)
    (root / "unsafe.html").write_bytes(b"<script>window.PWNED=1</script>")
    refs = {
        "image": {"path": "input.png", "sha256": hashlib.sha256(content).hexdigest()},
        "html": {
            "path": "unsafe.html",
            "sha256": hashlib.sha256((root / "unsafe.html").read_bytes()).hexdigest(),
        },
        "missing": {"path": "missing.png", "sha256": "a" * 64},
        "outside": {"path": "../../../private.png", "sha256": "a" * 64},
        "expired": {
            "path": "input.png",
            "sha256": "a" * 64,
            "expires_at": "2000-01-01T00:00:00+00:00",
        },
    }
    record = {
        "task_id": "one",
        "problem": "Public input",
        "raw_output": "α" * 70000,
        "predicted": "zero",
        "request_messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "https://unreachable.invalid/private?token=secret"
                        },
                    }
                ],
            }
        ],
        "ground_truth": "hidden-label",
        "task_attachments": refs,
        "metadata": {"execution_id": "physical-one"},
    }
    (tmp_path / "saved.jsonl").write_text(json.dumps(record) + "\n")
    ref = rows(tmp_path, "saved")[1][0][0]
    return ref, content, root


def test_media_loads_on_demand_verifies_digest_and_never_fetches_remote(
    tmp_path, monkeypatch
):
    ref, content, root = fixture(tmp_path)
    media = MediaWorkspace(tmp_path)
    from alphadiana.services.research import media as module

    read = module.read_bytes
    reads = []
    monkeypatch.setattr(
        module, "read_bytes", lambda *a, **kw: reads.append(a) or read(*a, **kw)
    )
    listing = media.media(source=ref)
    assert reads == [] and listing["network_reads"] == 0
    mapped = {
        item["name"] if isinstance(item["name"], str) else "remote": item
        for item in listing["items"]
    }

    def load(name):
        return media.read_media(source=ref, media_id=mapped[name]["id"])

    image = load("image")
    assert (
        image["mime"] == "image/png"
        and base64.b64decode(image["data_base64"]) == content
    )
    assert load("html")["preview"] is False
    assert load("missing")["state"] == "missing"
    assert load("outside")["state"] == "unavailable"
    assert load("expired")["state"] == "expired"
    assert (
        media._content(ref, "task_input", {"expires_at": "2000-01-01T00:00:00Z"})[0][
            "state"
        ]
        == "expired"
    )
    assert load("remote")["state"] == "remote_not_fetched"
    (root / "input.png").write_bytes(b"changed")
    assert load("image")["state"] == "digest_mismatch"
    with pytest.raises(FileNotFoundError):
        media.read_media(source=ref, media_id="unowned")


def test_media_upload_backup_restore_and_retention_preserve_source_identity(tmp_path):
    native = tmp_path / "native"
    native.mkdir()
    ref, content, _ = fixture(native)
    media = MediaWorkspace(native)
    args = {
        "source": ref,
        "name": "extra.png",
        "data_base64": base64.b64encode(content).decode(),
        "request_id": "upload",
    }
    uploaded = media.upload_media(**args)
    assert uploaded == media.upload_media(**args)
    items = media.media(source=ref)["items"]
    assert sum(row["kind"] == "uploaded_supplement" for row in items) == 1
    governance = GovernanceWorkspace(native)
    # Remove deliberately invalid required input refs from this independent lifecycle fixture.
    record = json.loads((native / "saved.jsonl").read_text())
    record["task_attachments"] = {}
    (native / "saved.jsonl").write_text(json.dumps(record) + "\n")
    ref2 = rows(native, "saved")[1][0][0]
    media.upload_media(**{**args, "source": ref2, "request_id": "current"})
    backup = governance.backup_workspace(run_ids=["saved"], request_id="backup")
    restored = tmp_path / "restored"
    GovernanceWorkspace.restore_workspace(native / backup["path"], restored)
    clone = MediaWorkspace(restored)
    item = next(
        row
        for row in clone.media(source=ref2)["items"]
        if row["kind"] == "uploaded_supplement"
    )
    assert (
        base64.b64decode(
            clone.read_media(source=ref2, media_id=item["id"])["data_base64"]
        )
        == content
    )
    gov = GovernanceWorkspace(restored)
    preview = gov.retention_preview(run_ids=["saved"])
    assert len(preview["derived_media"]) == 2 and not preview["blockers"]
    gov.apply_retention(preview=preview, confirm=True, request_id="delete")
    assert clone.objects("media_upload") == []
    with pytest.raises(FileNotFoundError):
        clone.upload_media(**{**args, "source": ref2, "request_id": "resurrect"})


def test_large_unicode_payload_pagination_diff_and_projection_drift(tmp_path):
    ref, _, _ = fixture(tmp_path)
    reader = PayloadReader(tmp_path, mask=lambda value: value)
    first = reader.read(source=ref, path=["raw_output"], limit=65535)
    second = reader.read(
        source=ref,
        path=["raw_output"],
        offset=first["next_offset"],
        expected_sha256=first["sha256"],
    )
    third = reader.read(
        source=ref,
        path=["raw_output"],
        offset=second["next_offset"],
        expected_sha256=first["sha256"],
    )
    assert (
        b"".join(
            base64.b64decode(page["data_base64"]) for page in (first, second, third)
        ).decode()
        == "α" * 70000
    )
    assert third["next_offset"] is None
    with pytest.raises(ValueError):
        reader.read(source=ref, path=["ground_truth"])
    with pytest.raises(ReviewConflict):
        reader.read(source=ref, path=["raw_output"], expected_sha256="a" * 64)
    comparison = reader.compare(
        left={"source": ref, "path": ["raw_output"]},
        right={"source": ref, "path": ["predicted"]},
    )
    assert not comparison["equal"] and comparison["first_different_byte"] == 0


def catalog(rate=2):
    return {
        "name": "Constructed prices",
        "currency": "USD",
        "as_of": "2026-11-15",
        "source": "Local declared fixture; no market pricing claim",
        "models": [
            {
                "model": "fixture",
                "provider": "local",
                "usd_per_million": {
                    "input": rate,
                    "output": 4,
                    "cache_read": rate,
                    "cache_write": rate,
                },
            }
        ],
    }


def test_prices_known_zero_cache_unknown_negative_and_decimal_exactness():
    entry = catalog()["models"][0]
    assert (
        estimate_request({"input_tokens": 0, "output_tokens": 0}, entry)["usd"] == "0"
    )
    assert (
        estimate_request({"input_tokens": 1000000, "output_tokens": 500000}, entry)[
            "usd"
        ]
        == "4"
    )
    differential = deepcopy(entry)
    differential["usd_per_million"]["cache_read"] = 0.5
    assert (
        estimate_request({"input_tokens": 10, "output_tokens": 2}, differential)[
            "reason"
        ]
        == "missing_cache_breakdown"
    )
    value = estimate_request(
        {
            "input_tokens": 10,
            "output_tokens": 2,
            "cache_read_tokens": 4,
            "cache_write_tokens": 2,
        },
        differential,
    )
    assert value["usd"] == "0.000022"
    assert (
        estimate_request(
            {
                "input_tokens": 2,
                "output_tokens": 2,
                "cache_read_tokens": 4,
                "cache_write_tokens": 0,
            },
            entry,
        )["state"]
        == "unavailable"
    )
    assert (
        estimate_request({"input_tokens": None, "output_tokens": 0}, entry)["usd"]
        is None
    )


def test_versioned_reports_reuse_canonical_requests_and_keep_old_estimates(
    tmp_path, monkeypatch
):
    from alphadiana.analysis.measurements import Measurement
    from alphadiana.services.research import pricing

    fixture(tmp_path)
    tables = {
        "attempts": [
            {
                "task_id": "one",
                "attempt_id": "attempt",
                "cost_usd": 0,
                "cost_provenance": "reported metadata.cost_usd",
            }
        ],
        "requests": [
            {
                "task_id": "one",
                "attempt_id": "attempt",
                "execution_id": "physical",
                "call_id": "one",
                "model": "fixture",
                "input_tokens": 1000000,
                "output_tokens": 0,
            }
        ],
    }
    monkeypatch.setattr(
        pricing.WorkflowMetrics,
        "measure",
        lambda self, sources: Measurement(deepcopy(tables)),
    )
    prices = PriceWorkspace(tmp_path)
    prices.save_catalog(
        catalog_id="local", expected_version=0, content=catalog(), request_id="v1"
    )
    first = prices.freeze_report(
        run_ids=["saved"], catalog_id="local", version=1, request_id="freeze"
    )
    assert first["content"]["total_estimate_usd"] == "2"
    prices.save_catalog(
        catalog_id="local", expected_version=1, content=catalog(3), request_id="v2"
    )
    assert (
        prices.estimate(run_ids=["saved"], catalog_id="local", version=2)[
            "total_estimate_usd"
        ]
        == "3"
    )
    assert prices.report(report_id=first["id"]) == first
    assert (
        first["content"]["provider_reported_attempts"][0]["provider_reported_usd"] == 0
    )
    tables["requests"] = []
    assert (
        prices.estimate(run_ids=["saved"], catalog_id="local", version=2)[
            "total_estimate_usd"
        ]
        is None
    )
    invalid = catalog()
    invalid["models"][0]["usd_per_million"]["input"] = -1
    with pytest.raises(ValueError):
        prices.save_catalog(
            catalog_id="bad", expected_version=0, content=invalid, request_id="bad"
        )


def test_price_report_reads_actual_canonical_capture_with_retry_cache_and_missing_usage(
    tmp_path,
):
    _ref, _, _ = fixture(tmp_path)
    record = json.loads((tmp_path / "saved.jsonl").read_text())
    record["metadata"]["cost_usd"] = 0
    (tmp_path / "saved.jsonl").write_text(json.dumps(record) + "\n")
    capture = {
        "schema_version": 1,
        "scope": "single_workflow_provider_capture",
        "result_sha256": hashlib.sha256(
            (tmp_path / "saved.jsonl").read_bytes()
        ).hexdigest(),
        "execution_id": "physical-one",
        "task_id": "one",
        "sample_index": 0,
        "complete": False,
        "requests": [],
    }
    for call, usage, status in [
        (
            "zero",
            {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
            },
            200,
        ),
        (
            "cache",
            {
                "prompt_tokens": 10,
                "completion_tokens": 2,
                "cache_read_tokens": 4,
                "cache_write_tokens": 2,
            },
            200,
        ),
        ("retry-failed", None, 503),
    ]:
        capture["requests"].append(
            {
                "call_id": call,
                "request": {
                    "model": "fixture",
                    "messages": [{"role": "user", "content": "Public input"}],
                },
                "response": {},
                "usage": usage,
                "status_code": status,
            }
        )
    (tmp_path / "saved.provider-capture.json").write_text(json.dumps(capture))
    prices = PriceWorkspace(tmp_path)
    content = catalog()
    content["models"][0]["usd_per_million"]["cache_read"] = 0.5
    prices.save_catalog(
        catalog_id="local", expected_version=0, content=content, request_id="catalog"
    )
    report = prices.estimate(run_ids=["saved"], catalog_id="local", version=1)
    assert report["physical_requests"] == 3 and report["estimated_requests"] == 2
    assert (
        report["requests"][0]["usd"] == "0"
        and report["requests"][1]["usd"] == "0.000022"
    )
    assert report["total_estimate_usd"] is None and report["missing_requests"] == 1
    assert report["provider_reported_attempts"][0]["provider_reported_usd"] == 0


def test_inspection_summary_preserves_source_and_marks_partial_payload(tmp_path):
    from alphadiana.results.review.workspace import ReviewWorkspace

    ref, _, _ = fixture(tmp_path)
    summary = ReviewWorkspace(tmp_path).inspect_summary(source=ref)
    assert summary["source"] == ref and summary["payload_coverage"].startswith(
        "partial"
    )
    assert len(summary["raw_output"].encode()) < 65536
    assert (
        PayloadReader(tmp_path, mask=lambda value: value).read(
            source=ref, path=["raw_output"]
        )["bytes"]
        == 140000
    )
