"""Public evaluation dashboard provider; importing it starts no services or jobs.

Job persistence, cancellation, resume, credential references, saved results and
analysis worker ownership remain in Diana. Presentation clients use these APIs
without importing private HTTP route modules.
"""

import os
from pathlib import Path

from alphadiana.results.review import ReviewConflict, ReviewWorkspace
from alphadiana.services.evaluation import models
from alphadiana.services.evaluation.analysis_jobs import AnalysisJobs
from alphadiana.services.evaluation.data_loader import DataLoader
from alphadiana.services.evaluation.job_manager import (
    JobManager,
    UncertainDeploymentError,
)
from alphadiana.services.evaluation.sandbox_manager import SandboxManager
from alphadiana.services.evaluation.service import DashboardError, DashboardService
from alphadiana.services.research.service import RESEARCH_API_VERSION, ResearchService

REVIEW_API_VERSION = 1
DASHBOARD_API_VERSION = 1


def default_dashboard_paths() -> tuple[Path, Path]:
    """Preserve the historical environment overrides and Diana checkout defaults."""
    root = Path(__file__).resolve().parents[3]
    return (
        Path(os.environ.get("ALPHADIANA_RESULTS_DIR", str(root / "results"))),
        Path(os.environ.get("ALPHADIANA_CONFIGS_DIR", str(root / "configs"))),
    )


__all__ = [
    "DASHBOARD_API_VERSION",
    "RESEARCH_API_VERSION",
    "REVIEW_API_VERSION",
    "AnalysisJobs",
    "DashboardError",
    "DashboardService",
    "DataLoader",
    "JobManager",
    "ResearchService",
    "ReviewConflict",
    "ReviewWorkspace",
    "SandboxManager",
    "UncertainDeploymentError",
    "default_dashboard_paths",
    "models",
]
