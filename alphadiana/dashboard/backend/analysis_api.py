"""Compatibility router forwarding to the Core evaluation presentation."""

from alphacore_gui.evaluation.analysis_api import create_router

analysis_jobs = None


def init_analysis_jobs(jobs):
    global analysis_jobs
    analysis_jobs = jobs


class _LegacyJobs:
    def __getattr__(self, name):
        if analysis_jobs is None:
            raise RuntimeError("AnalysisJobs not initialized")
        return getattr(analysis_jobs, name)


router = create_router(_LegacyJobs())
