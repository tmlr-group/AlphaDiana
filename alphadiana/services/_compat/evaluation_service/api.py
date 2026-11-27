"""Versioned dashboard entry point for installed Core GUI releases."""

from alphadiana.services.evaluation import api
from alphadiana.services.evaluation.api import (
    DASHBOARD_API_VERSION as DASHBOARD_API_VERSION,
    RESEARCH_API_VERSION as RESEARCH_API_VERSION,
    REVIEW_API_VERSION as REVIEW_API_VERSION,
    AnalysisJobs as AnalysisJobs,
    DashboardError as DashboardError,
    DashboardService as DashboardService,
    DataLoader as DataLoader,
    JobManager as JobManager,
    ResearchService as ResearchService,
    ReviewConflict as ReviewConflict,
    ReviewWorkspace as ReviewWorkspace,
    SandboxManager as SandboxManager,
    UncertainDeploymentError as UncertainDeploymentError,
    default_dashboard_paths as default_dashboard_paths,
    models as models,
)

__all__ = api.__all__
