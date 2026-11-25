"""Supported dashboard imports retain the canonical service objects and paths."""

import importlib
import pickle
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "name",
    [
        "analysis_jobs",
        "data_loader",
        "job_manager",
        "models",
        "sandbox_manager",
        "service",
    ],
)
def test_service_module_is_the_canonical_owner(name):
    canonical = importlib.import_module("alphadiana.services.evaluation." + name)
    assert canonical.__name__ == "alphadiana.services.evaluation." + name


def test_versioned_dashboard_exports_keep_exact_objects():
    legacy = importlib.import_module("alphadiana.evaluation_service.api")
    canonical = importlib.import_module("alphadiana.services.evaluation.api")
    assert legacy.__all__ == canonical.__all__
    assert canonical.DASHBOARD_API_VERSION == 1
    assert all(
        getattr(legacy, name) is getattr(canonical, name) for name in legacy.__all__
    )


def test_canonical_patch_target_reaches_the_actual_job_manager(monkeypatch):
    from alphadiana.services.evaluation import api, job_manager

    monkeypatch.setattr(job_manager, "_SECRET_FIELD_NAMES", {"fixture_credential"})
    assert api.JobManager is job_manager.JobManager
    assert job_manager._mask_secret_fields({"fixture_credential": "private"}) == {
        "fixture_credential": "***"
    }


def test_canonical_model_pickle_lookup_resolves_class():
    from alphadiana.services.evaluation.models import JobStatus

    # Older dashboard pickles resolve to the same class as newly written ones.
    restored = pickle.loads(b"calphadiana.evaluation_service.models\nJobStatus\n.")
    assert restored is JobStatus
    original = JobStatus(job_id="job", run_id="run", status="interrupted")
    assert pickle.loads(pickle.dumps(original)) == original


def test_moved_services_preserve_root_and_resource_defaults(tmp_path, monkeypatch):
    import alphadiana
    from alphadiana.services.evaluation import api, sandbox_manager
    from alphadiana.services.evaluation.service import DashboardService

    root = Path(alphadiana.__file__).resolve().parent.parent
    monkeypatch.delenv("ALPHADIANA_RESULTS_DIR", raising=False)
    monkeypatch.delenv("ALPHADIANA_CONFIGS_DIR", raising=False)
    assert api.default_dashboard_paths() == (root / "results", root / "configs")
    assert sandbox_manager.PROJECT_ROOT == root
    assert sandbox_manager.DEPLOY_DIR == root / "alphadiana/harness/openclaw/deploy"
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    try:
        assert service.dotenv_path == root / ".env"
    finally:
        service.close()


def test_service_package_import_does_not_load_ui_or_start_runtime():
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            """
import sys
import alphadiana.evaluation_service
import alphadiana.research
import alphadiana.services.evaluation
assert 'alphadiana.services.evaluation.job_manager' not in sys.modules
assert 'alphadiana.services.evaluation.analysis_jobs' not in sys.modules
assert 'alphadiana.services.research.governance' not in sys.modules
assert 'alphacore_gui' not in sys.modules
assert 'alphaapollo' not in sys.modules
assert 'alphahebe' not in sys.modules
""",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr



def test_legacy_workspace_entry_points_export_current_types():
    from alphadiana.research.governance import GovernanceWorkspace
    from alphadiana.research.service import ResearchService

    from alphadiana.results import review
    from alphadiana.review import ReviewConflict, ReviewWorkspace
    from alphadiana.services.research import governance, service

    assert GovernanceWorkspace is governance.GovernanceWorkspace
    assert ResearchService is service.ResearchService
    assert ReviewConflict is review.ReviewConflict
    assert ReviewWorkspace is review.ReviewWorkspace


def test_legacy_endpoint_validation_imports_current_service():
    from alphadiana.evaluation_service.models import CreateJobRequest
    from alphadiana.evaluation_service.service import DashboardService

    from alphadiana.services.evaluation import models, service

    assert CreateJobRequest is models.CreateJobRequest
    assert DashboardService is service.DashboardService
