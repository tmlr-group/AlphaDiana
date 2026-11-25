"""Persist dashboard analysis jobs and run the canonical analyzer in a subprocess.

One worker at a time bounds local rendering and optional judge requests. Each job
owns its export directory; the saved-run evidence is only read. Status files are
atomic so polling cannot observe partially written JSON.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from alphadiana.services.evaluation.models import (
    AnalysisJobStatus,
    AnalysisOutputFile,
    CreateAnalysisRequest,
)

_ACTIVE = {"pending", "running"}


def _save(directory: Path, job: AnalysisJobStatus) -> None:
    temporary = directory / "status.tmp"
    temporary.write_text(job.model_dump_json(indent=2), encoding="utf-8")
    temporary.replace(directory / "status.json")


def _read(directory: Path) -> AnalysisJobStatus:
    return AnalysisJobStatus.model_validate_json(
        (directory / "status.json").read_text(encoding="utf-8")
    )


def _signal_owned_group(process: subprocess.Popen, signum: int) -> None:
    """Handle Darwin's exiting-group EPERM only after proving it disappeared."""
    try:
        os.killpg(process.pid, signum)
    except ProcessLookupError:
        return
    except PermissionError as error:
        try:
            process.wait(timeout=0.1)
        except subprocess.TimeoutExpired:
            raise error
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            raise error
        raise error


def _sources(results: Path, request: CreateAnalysisRequest) -> list[Path]:
    paths = []
    for run in request.run_ids:
        path = (results / f"{run}.jsonl").resolve()
        if not path.is_relative_to(results) or not path.is_file():
            raise FileNotFoundError(f"Saved run not found: {run}")
        paths.append(path)
    return paths


def _analyzer(paths: list[Path], request: CreateAnalysisRequest):
    import alphadiana as ad

    # Keep absent settings absent: Analyzer enables judges if any model setting
    # is provided, even when judge=False.
    options = {"judge": request.judge}
    if request.judge:
        options.update(model=request.model, base_url=request.base_url)
    return ad.analyzer(paths, **options)


class AnalysisJobs:
    def __init__(self, results_dir: str | Path):
        self.results = Path(results_dir).expanduser().resolve()
        self.root = self.results / ".analyses"
        self._processes: dict[str, subprocess.Popen] = {}
        self._lock = threading.RLock()
        # Recover only after the previous worker has released its slot.
        for path in self.root.glob("*/status.json"):
            self.get(path.parent.name)

    @contextmanager
    def _worker_slot(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / "worker.lock").open("a") as slot:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Close our descriptor without LOCK_UN: the worker inherits this
            # open file description and must retain the lock until it exits.
            yield slot

    def _directory(self, job_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise FileNotFoundError("Analysis job not found")
        directory = self.root / job_id
        if not (directory / "status.json").is_file():
            raise FileNotFoundError("Analysis job not found")
        return directory

    def get(self, job_id: str) -> AnalysisJobStatus:
        with self._lock:
            directory = self._directory(job_id)
            process = self._processes.get(job_id)
            exit_code = process.poll() if process is not None else None
            job = _read(directory)
            if process is not None and exit_code is not None:
                del self._processes[job_id]
                if process.stdin is not None:
                    process.stdin.close()
                if job.status in _ACTIVE:
                    job.status, job.phase = "failed", "failed"
                    job.error = (
                        f"Analysis worker exited without outputs (exit {exit_code})."
                    )
                    _save(directory, job)
            elif process is None and job.status in _ACTIVE:
                try:
                    with self._worker_slot():
                        job = _read(directory)
                        if job.status in _ACTIVE:
                            job.status, job.phase = "interrupted", "interrupted"
                            job.error = "Dashboard restarted during analysis. Submit a new analysis."
                            _save(directory, job)
                except BlockingIOError:
                    # A surviving worker still owns the slot. Its parent pipe
                    # will close on backend exit; until then keep it active.
                    pass
            return job

    def list(self) -> list[AnalysisJobStatus]:
        with self._lock:
            return sorted(
                (self.get(p.parent.name) for p in self.root.glob("*/status.json")),
                key=lambda job: job.created_at,
                reverse=True,
            )

    def create(self, request: CreateAnalysisRequest) -> AnalysisJobStatus:
        with self._lock:
            if any(job.status in _ACTIVE for job in self.list()):
                raise RuntimeError(
                    "An analysis is already running. Wait for it to finish."
                )
            paths = _sources(self.results, request)
            # Resolve judge configuration and optional dependencies before launch.
            _analyzer(paths, request)
            import importlib.util

            if importlib.util.find_spec("matplotlib") is None:
                raise ValueError(
                    "Install analysis dependencies: pip install -e '.[dashboard,analysis]'"
                )
            try:
                with self._worker_slot() as slot:
                    return self._start(request, slot.fileno())
            except BlockingIOError as exc:
                raise RuntimeError(
                    "An analysis is already running. Wait for it to finish."
                ) from exc

    def _start(self, request: CreateAnalysisRequest, slot_fd: int) -> AnalysisJobStatus:
        job = AnalysisJobStatus(
            job_id=uuid4().hex,
            request=request,
            status="pending",
            phase="pending",
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        directory = self.root / job.job_id
        directory.mkdir(parents=True)
        _save(directory, job)
        try:
            with (directory / "worker.log").open("w") as log:
                self._processes[job.job_id] = subprocess.Popen(
                    [sys.executable, "-m", __name__, str(self.results), job.job_id],
                    cwd=Path(__file__).resolve().parents[3],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.PIPE,
                    pass_fds=(slot_fd,),
                    start_new_session=True,
                )
        except OSError as exc:
            job.status, job.phase, job.error = "failed", "failed", str(exc)
            _save(directory, job)
        return job

    def _completed_directory(self, job_id: str) -> Path:
        if self.get(job_id).status != "completed":
            raise RuntimeError("Analysis outputs are available only after completion")
        return self._directory(job_id)

    def report(self, job_id: str) -> dict:
        path = self._completed_directory(job_id) / "output" / "report.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def files(self, job_id: str) -> list[AnalysisOutputFile]:
        output = self._completed_directory(job_id) / "output"
        return [
            AnalysisOutputFile(name=p.name, size_bytes=p.stat().st_size)
            for p in sorted(output.iterdir())
            if p.is_file() and not p.is_symlink()
        ]

    def file(self, job_id: str, name: str) -> Path:
        directory = self._completed_directory(job_id)
        if name not in {entry.name for entry in self.files(job_id)}:
            raise FileNotFoundError("Analysis output not found")
        return directory / "output" / name

    def archive(self, job_id: str) -> Path:
        return self._completed_directory(job_id) / "outputs.zip"

    def outputs(self, job_id: str) -> dict:
        """Describe completed canonical exports without exposing worker internals."""
        receipt = json.loads(self.file(job_id, "export.json").read_text(encoding="utf-8"))
        return {
            "report": self.report(job_id),
            "files": self.files(job_id),
            "skipped": receipt["skipped"],
        }

    def close(self) -> None:
        with self._lock:
            for job_id, process in list(self._processes.items()):
                if process.poll() is None:
                    _signal_owned_group(process, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        _signal_owned_group(process, signal.SIGKILL)
                        process.wait()
                directory = self._directory(job_id)
                if process.stdin is not None:
                    process.stdin.close()
                job = _read(directory)
                if job.status in _ACTIVE:
                    job.status, job.phase = "interrupted", "interrupted"
                    job.error = (
                        "Dashboard stopped during analysis. Submit a new analysis."
                    )
                    _save(directory, job)
            self._processes.clear()


def _run(results: Path, job_id: str) -> int:
    directory = results / ".analyses" / job_id
    job = _read(directory)
    try:
        job.status, job.phase = "running", "computing"
        _save(directory, job)
        paths = _sources(results, job.request)
        # Empty inputs are a failed job, not a successful all-zero report. Keep
        # this policy at the dashboard boundary; the Python API stays unchanged.
        from alphadiana.results.artifacts import Artifacts

        for path in paths:
            if not Artifacts(path).records():
                raise ValueError(f"Saved run has no observations: {path.stem}")
        report = _analyzer(paths, job.request).compute()
        job.phase = "exporting"
        _save(directory, job)
        from alphadiana.analysis.export import export_report

        export_report(report, directory / "output", formats=job.request.formats)
        shutil.make_archive(str(directory / "outputs"), "zip", directory / "output")
        job.status, job.phase = "completed", "completed"
        _save(directory, job)
        return 0
    except Exception as exc:
        message = str(exc)
        for key in ("ANALYSIS_API_KEY", "OPENAI_API_KEY"):
            secret = os.environ.get(key)
            if secret:
                message = message.replace(secret, "[redacted]")
        job.status, job.phase = "failed", "failed"
        job.error = f"{type(exc).__name__}: {message}"
        _save(directory, job)
        return 1


def _watch_parent() -> None:
    def stop_on_disconnect():
        # The backend holds the write end and never sends input. EOF also
        # detects SIGKILL/OOM, when its lifespan cleanup cannot run.
        os.read(sys.stdin.fileno(), 1)
        os.killpg(os.getpgrp(), signal.SIGKILL)

    threading.Thread(target=stop_on_disconnect, daemon=True).start()


if __name__ == "__main__":
    _watch_parent()
    raise SystemExit(_run(Path(sys.argv[1]).resolve(), sys.argv[2]))
