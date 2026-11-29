"""Dashboard HTTP -> real worker -> canonical report/export contract.

The small saved records below are constructed fixtures. They test absent and
present evidence without a solver, GPU, or external annotation service.
"""

import io
import json
import os
import signal
import subprocess
import sys
import time
import zipfile

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("matplotlib")
from alphacore_gui.evaluation.analysis_api import create_router
from fastapi import FastAPI
from fastapi.testclient import TestClient

import alphadiana as ad
from alphadiana.services.evaluation.analysis_jobs import AnalysisJobs
from alphadiana.services.evaluation.models import CreateAnalysisRequest


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    jobs = AnalysisJobs(tmp_path)
    app = FastAPI()
    app.include_router(create_router(jobs))
    with TestClient(app) as client:
        yield client, jobs
    jobs.close()


def saved_run(root, name="run", *, entropy=False):
    row = dict(
        task_id="t",
        sample_index=0,
        correct=True,
        score=1,
        token_usage={"completion_tokens": 16},
        wall_time_sec=2,
    )
    if entropy:
        logprobs = root / name / "logprobs" / "t.jsonl"
        logprobs.parent.mkdir(parents=True)
        token = dict(
            call_id="one",
            follows_tool_result=True,
            top_logprobs=[{"token": "a", "logprob": -1}, {"token": "b", "logprob": -1}],
        )
        logprobs.write_text(
            "".join(
                json.dumps(dict(token, call_token_index=i)) + "\n" for i in range(16)
            )
        )
        row["artifact_manifest"] = {"files": {"logprobs_float": "logprobs/t.jsonl"}}
    path = root / f"{name}.jsonl"
    path.write_text(json.dumps(row) + "\n")
    return path


def wait_for_job(client, job_id):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        response = client.get(f"/api/analyses/{job_id}")
        assert response.status_code == 200
        job = response.json()
        if job["status"] not in {"pending", "running"}:
            return job
        time.sleep(0.05)
    pytest.fail("Analysis worker did not finish within 60 seconds")


def test_http_analysis_matches_python_and_downloads(dashboard, tmp_path, monkeypatch):
    client, jobs = dashboard
    # Even a configured judge must not run unless the request opts in.
    monkeypatch.setenv("ANALYSIS_MODEL", "must-not-run")
    monkeypatch.setenv("ANALYSIS_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("ANALYSIS_API_KEY", "private-fixture-key")
    paths = [saved_run(tmp_path), saved_run(tmp_path, "with_entropy", entropy=True)]
    originals = [p.read_bytes() for p in paths]
    response = client.post(
        "/api/analyses",
        json={"run_ids": [p.stem for p in paths], "formats": ["png", "svg", "pdf"]},
    )
    assert response.status_code == 201, response.text
    job_id = response.json()["job_id"]
    job = wait_for_job(client, job_id)
    assert job["status"] == "completed", job
    outputs = client.get(f"/api/analyses/{job_id}/outputs").json()
    # Compare JSON representations: canonical dataclass tuples serialize as lists.
    expected = json.loads(json.dumps(ad.analyzer(paths).compute()))
    assert outputs["report"] == expected
    assert set(expected["analyses"]) == {
        "execution",
        "request_entropy",
        "entropy",
        "workflow",
    }
    attempts = expected["analyses"]["workflow"]["tables"]["attempts"]
    assert [(row["run"], row["task_id"]) for row in attempts] == [
        ("run", "t"),
        ("with_entropy", "t"),
    ]
    assert expected["analyses"]["entropy"]["coverage"]["run"]["missing_sidecars"] == 1
    assert expected["analyses"]["entropy"]["tables"]["post_tool_entropy"]
    assert [p.read_bytes() for p in paths] == originals
    for extension in ("png", "svg", "pdf", "data.json"):
        assert any(f["name"].endswith("." + extension) for f in outputs["files"])
    figure = next(f["name"] for f in outputs["files"] if f["name"].endswith(".png"))
    download = client.get(f"/api/analyses/{job_id}/files/{figure}?download=true")
    assert download.status_code == 200
    assert download.content.startswith(b"\x89PNG")
    assert "attachment" in download.headers["content-disposition"]
    archive = client.get(f"/api/analyses/{job_id}/download")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as bundle:
        assert json.loads(bundle.read("report.json")) == expected
        assert figure in bundle.namelist()
    assert client.get(f"/api/analyses/{job_id}/files/status.json").status_code == 404
    assert "private-fixture-key" not in (jobs.root / job_id / "status.json").read_text()
    assert AnalysisJobs(tmp_path).get(job_id).status == "completed"


@pytest.mark.parametrize(
    "body",
    [
        {"run_ids": []},
        {"run_ids": ["../outside"]},
        {"run_ids": ["run", "run"]},
        {"run_ids": ["run"], "formats": []},
        {"run_ids": ["run"], "formats": ["html"]},
        {"run_ids": ["run"], "model": "implicit-judge"},
        {"run_ids": ["run"], "api_key": "never-persist"},
    ],
)
def test_invalid_requests_have_no_side_effects(dashboard, body):
    client, jobs = dashboard
    assert client.post("/api/analyses", json=body).status_code == 422
    assert not jobs.root.exists()


def test_missing_and_escaped_runs_are_rejected(dashboard, tmp_path):
    client, jobs = dashboard
    assert (
        client.post("/api/analyses", json={"run_ids": ["missing"]}).status_code == 404
    )
    outside = tmp_path.parent / f"outside-{tmp_path.name}.jsonl"
    outside.write_text('{"task_id":"private"}\n')
    try:
        (tmp_path / "escape.jsonl").symlink_to(outside)
        assert (
            client.post("/api/analyses", json={"run_ids": ["escape"]}).status_code
            == 404
        )
    finally:
        outside.unlink()
    assert not jobs.root.exists()


@pytest.mark.parametrize(
    "content, message",
    [
        ("", "no observations"),
        ("not json\n", "Invalid artifact record"),
        (
            '{"task_id":"t", "artifact_manifest":{"files":{"logprobs_float":"missing.jsonl"}}}\n',
            "FileNotFoundError",
        ),
    ],
)
def test_empty_malformed_and_damaged_evidence_fail(
    dashboard, tmp_path, content, message
):
    client, _ = dashboard
    (tmp_path / "broken.jsonl").write_text(content)
    response = client.post("/api/analyses", json={"run_ids": ["broken"]})
    assert response.status_code == 201
    job_id = response.json()["job_id"]
    job = wait_for_job(client, job_id)
    assert job["status"] == "failed"
    assert message in job["error"]
    assert client.get(f"/api/analyses/{job_id}/outputs").status_code == 409
    assert client.get(f"/api/analyses/{job_id}/download").status_code == 409


def test_judge_configuration_is_validated_before_launch(
    dashboard, tmp_path, monkeypatch
):
    client, jobs = dashboard
    saved_run(tmp_path)
    for name in (
        "ANALYSIS_MODEL",
        "ANALYSIS_BASE_URL",
        "ANALYSIS_API_KEY",
        "OPENAI_MODEL",
        "OPENAI_MODEL_NAME",
        "JUDGE_MODEL",
        "OPENAI_BASE_URL",
        "JUDGE_API_BASE",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    response = client.post("/api/analyses", json={"run_ids": ["run"], "judge": True})
    assert response.status_code == 400
    assert "Configure the judge" in response.json()["detail"]
    assert not jobs.root.exists()


def test_worker_crash_and_shutdown_are_visible(dashboard, tmp_path, monkeypatch):
    import subprocess

    from alphadiana.services.evaluation import analysis_jobs

    client, jobs = dashboard
    saved_run(tmp_path)
    real_popen = subprocess.Popen

    def sleeping_worker(*args, **kwargs):
        return real_popen(
            [os.sys.executable, "-c", "import time; time.sleep(120)"], **kwargs
        )

    monkeypatch.setattr(analysis_jobs.subprocess, "Popen", sleeping_worker)
    first = jobs.create(CreateAnalysisRequest(run_ids=["run"]))
    assert client.post("/api/analyses", json={"run_ids": ["run"]}).status_code == 409
    assert client.get(f"/api/analyses/{first.job_id}/outputs").status_code == 409
    process = jobs._processes[first.job_id]
    os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=5)
    assert jobs.get(first.job_id).status == "failed"
    second = jobs.create(CreateAnalysisRequest(run_ids=["run"]))
    jobs.close()
    assert jobs.get(second.job_id).status == "interrupted"
    assert AnalysisJobs(tmp_path).get(second.job_id).status == "interrupted"


@pytest.mark.parametrize("stage", ["startup", "computing"])
def test_abrupt_backend_exit_stops_worker_before_resubmission(tmp_path, stage):
    """Exercise the real worker entry point, inherited lock and parent pipe."""
    saved_run(tmp_path)
    ready = tmp_path / "ready"
    release = tmp_path / "release"
    identity = tmp_path / "owner.json"
    # Block locally before entry or inside computation; no judge or GPU runs.
    worker_code = f"""
import runpy, time
from pathlib import Path
import alphadiana.analysis.pipeline as pipeline
ready, release = Path({str(ready)!r}), Path({str(release)!r})
def compute(self):
    ready.touch()
    time.sleep(120)
pipeline.Analyzer.compute = compute
if {stage!r} == 'startup':
    ready.touch()
    while not release.exists():
        time.sleep(0.01)
runpy.run_module('alphadiana.services.evaluation.analysis_jobs', run_name='__main__')
"""
    owner_code = f"""
import json, subprocess, time
from pathlib import Path
from alphadiana.services.evaluation.analysis_jobs import AnalysisJobs
from alphadiana.services.evaluation.models import CreateAnalysisRequest
popen = subprocess.Popen
def worker(args, **kwargs):
    return popen([args[0], '-c', {worker_code!r}, *args[3:]], **kwargs)
subprocess.Popen = worker
jobs = AnalysisJobs({str(tmp_path)!r})
job = jobs.create(CreateAnalysisRequest(run_ids=['run']))
Path({str(identity)!r}).write_text(json.dumps({{'job_id': job.job_id, 'pid': jobs._processes[job.job_id].pid}}))
time.sleep(120)
"""
    owner = subprocess.Popen([sys.executable, "-c", owner_code])
    restarted = None
    worker_pid = None
    try:
        deadline = time.monotonic() + 15
        while not (identity.exists() and ready.exists()):
            assert owner.poll() is None, "Backend fixture exited before worker startup"
            assert time.monotonic() < deadline, "Worker did not reach its checkpoint"
            time.sleep(0.02)
        info = json.loads(identity.read_text())
        worker_pid = info["pid"]
        restarted = AnalysisJobs(tmp_path)
        assert restarted.get(info["job_id"]).status in {"pending", "running"}
        with pytest.raises(RuntimeError, match="already running"):
            restarted.create(CreateAnalysisRequest(run_ids=["run"]))

        owner.kill()  # No graceful shutdown or jobs.close().
        owner.wait(timeout=5)
        if stage == "startup":
            # The old worker still holds the slot before its parent watcher starts.
            with pytest.raises(RuntimeError, match="already running"):
                restarted.create(CreateAnalysisRequest(run_ids=["run"]))
            release.touch()
        deadline = time.monotonic() + 10
        while restarted.get(info["job_id"]).status != "interrupted":
            assert time.monotonic() < deadline, "Orphan worker did not release its slot"
            time.sleep(0.02)
        # Recovery means the inherited lock was released by worker termination.
        new = restarted.create(CreateAnalysisRequest(run_ids=["run"], formats=["svg"]))
        deadline = time.monotonic() + 30
        while restarted.get(new.job_id).status in {"pending", "running"}:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert restarted.get(new.job_id).status == "completed"
        assert restarted.get(info["job_id"]).status == "interrupted"
    finally:
        if owner.poll() is None:
            owner.kill()
        owner.wait(timeout=5)
        if worker_pid is not None:
            try:
                os.killpg(worker_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if restarted is not None:
            restarted.close()


@pytest.mark.parametrize("valid_response", [True, False])
def test_opt_in_annotations_use_same_analyzer_and_surface_judge_errors(
    dashboard, tmp_path, monkeypatch, valid_response
):
    """A local HTTP fixture exercises both annotation plugins in the worker."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    client, _ = dashboard
    path = saved_run(tmp_path)
    record = json.loads(path.read_text())
    record.update(correct=False, score=0, problem="Check the tool", ground_truth="ok")
    record["artifact_manifest"] = {"files": {"normalized_trace": "trace.json"}}
    path.write_text(json.dumps(record) + "\n")
    trace = tmp_path / "run" / "artifacts" / "trace.json"
    trace.parent.mkdir(parents=True)
    trace.write_text(
        json.dumps({"steps": [{"role": "assistant", "content": "tool failed"}]})
    )
    requests = []

    class Judge(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            evidence = json.loads(request["messages"][1]["content"].split("\n", 1)[1])
            requests.append(evidence)
            if not valid_response:
                answer = {"invalid": True}
            elif "sources" in evidence:
                answer = {
                    "actions": [
                        dict(
                            source_id=b["source_id"],
                            start=0,
                            end=b["length"],
                            label="Reasoning",
                        )
                        for b in evidence["sources"]
                        if b["target"]
                    ]
                }
            else:
                answer = {"labels": [{"code": "TE-2", "quote": "tool failed"}]}
            body = json.dumps(
                {
                    "id": "fixture",
                    "object": "chat.completion",
                    "model": "fixture",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(answer),
                            },
                        }
                    ],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Judge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("ANALYSIS_MODEL", "fixture")
    monkeypatch.setenv("ANALYSIS_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("ANALYSIS_API_KEY", "fixture-secret")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    try:
        response = client.post(
            "/api/analyses",
            json={"run_ids": ["run"], "judge": True, "formats": ["svg"]},
        )
        assert response.status_code == 201, response.text
        job_id = response.json()["job_id"]
        job = wait_for_job(client, job_id)
        if valid_response:
            assert job["status"] == "completed", job
            outputs = client.get(f"/api/analyses/{job_id}/outputs").json()
            expected = json.loads(json.dumps(ad.analyzer(path, judge=True).compute()))
            assert outputs["report"] == expected
            analyses = expected["analyses"]
            assert analyses["annotated_actions"]["tables"]["annotations"]
            assert analyses["failure_annotations"]["coverage"]["run"]["annotated"] == 1
            assert (
                len(requests) == 2
            )  # Python API reused the identical validated cache.
        else:
            assert job["status"] == "failed", job
            assert "ValueError" in job["error"]
            assert client.get(f"/api/analyses/{job_id}/outputs").status_code == 409
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
