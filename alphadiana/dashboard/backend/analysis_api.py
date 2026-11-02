"""HTTP interface for saved-run analysis jobs and their completed exports."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from alphadiana.dashboard.backend.analysis_jobs import AnalysisJobs
from alphadiana.dashboard.backend.models import AnalysisJobStatus, CreateAnalysisRequest

router = APIRouter(prefix="/api/analyses", tags=["analysis"])
analysis_jobs: AnalysisJobs | None = None


def init_analysis_jobs(jobs: AnalysisJobs) -> None:
    global analysis_jobs
    analysis_jobs = jobs


def _jobs() -> AnalysisJobs:
    if analysis_jobs is None:
        raise RuntimeError("AnalysisJobs not initialized")
    return analysis_jobs


@router.get("", response_model=list[AnalysisJobStatus])
def list_analyses():
    return _jobs().list()


@router.post("", response_model=AnalysisJobStatus, status_code=201)
def create_analysis(request: CreateAnalysisRequest):
    try:
        return _jobs().create(request)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/{job_id}", response_model=AnalysisJobStatus)
def get_analysis(job_id: str):
    try:
        return _jobs().get(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


def _completed(job_id: str) -> AnalysisJobs:
    job = get_analysis(job_id)
    if job.status != "completed":
        raise HTTPException(409, "Analysis outputs are available only after completion")
    return _jobs()


@router.get("/{job_id}/outputs")
def get_outputs(job_id: str):
    jobs = _completed(job_id)
    receipt = json.loads(jobs.file(job_id, "export.json").read_text(encoding="utf-8"))
    return {
        "report": jobs.report(job_id),
        "files": jobs.files(job_id),
        "skipped": receipt["skipped"],
    }


@router.get("/{job_id}/files/{name}")
def get_output_file(job_id: str, name: str, download: bool = False):
    jobs = _completed(job_id)
    try:
        path = jobs.file(job_id, name)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(
        path,
        filename=name if download else None,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/{job_id}/download")
def download_outputs(job_id: str):
    return FileResponse(
        _completed(job_id).archive(job_id),
        media_type="application/zip",
        filename=f"analysis-{job_id}.zip",
    )
