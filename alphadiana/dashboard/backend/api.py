"""Compatibility router; Core owns HTTP and Diana owns domain operations."""

from fastapi import HTTPException
from alphacore_gui.evaluation.api import create_router
from alphadiana.dashboard.api import (
    DashboardError,
    DashboardService,
    default_dashboard_paths,
)

loader = None
job_manager = None
sandbox_manager = None
_service_instance = None


def _service():
    global _service_instance
    if _service_instance is None:
        _service_instance = DashboardService(*default_dashboard_paths())
    for name, value in (
        ("loader", loader),
        ("job_manager", job_manager),
        ("sandbox_manager", sandbox_manager),
    ):
        if value is not None:
            setattr(_service_instance, name, value)
    return _service_instance


def init_loader(value):
    global loader
    loader = value


def init_job_manager(value):
    global job_manager
    job_manager = value


def init_sandbox_manager(value):
    global sandbox_manager
    sandbox_manager = value


class _LegacyService:
    def __getattr__(self, name):
        method = getattr(_service(), name)
        if __import__("inspect").iscoroutinefunction(method):

            async def invoke(*args, **kwargs):
                try:
                    return await method(*args, **kwargs)
                except DashboardError as error:
                    raise HTTPException(error.status_code, error.detail) from error
        else:

            def invoke(*args, **kwargs):
                try:
                    return method(*args, **kwargs)
                except DashboardError as error:
                    raise HTTPException(error.status_code, error.detail) from error

        return invoke


router = create_router(_LegacyService())


def __getattr__(name):
    return getattr(_LegacyService(), name)
