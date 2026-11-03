"""Public evaluation dashboard provider; importing it starts no services or jobs.

Job persistence, cancellation, resume, credential references, saved results and
analysis worker ownership remain in Diana. Presentation clients use these APIs
without importing private HTTP route modules.
"""

import os
from pathlib import Path

from alphadiana.dashboard.backend import models
from alphadiana.dashboard.backend.analysis_jobs import AnalysisJobs
from alphadiana.dashboard.backend.data_loader import DataLoader
from alphadiana.dashboard.backend.job_manager import JobManager
from alphadiana.dashboard.backend.sandbox_manager import SandboxManager
from alphadiana.dashboard.backend.service import DashboardError, DashboardService

DASHBOARD_API_VERSION = 1


def default_dashboard_paths() -> tuple[Path, Path]:
    """Preserve the historical environment overrides and Diana checkout defaults."""
    root = Path(__file__).resolve().parents[2]
    return (
        Path(os.environ.get("ALPHADIANA_RESULTS_DIR", str(root / "results"))),
        Path(os.environ.get("ALPHADIANA_CONFIGS_DIR", str(root / "configs"))),
    )


__all__ = [
    "DASHBOARD_API_VERSION",
    "DashboardService",
    "DashboardError",
    "DataLoader",
    "JobManager",
    "SandboxManager",
    "AnalysisJobs",
    "models",
    "default_dashboard_paths",
]
