"""Supported dashboard imports retain the canonical service objects and paths."""

import importlib
import pickle
from pathlib import Path
import subprocess
import sys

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
def test_legacy_service_module_is_the_canonical_owner(name):
    legacy = importlib.import_module("alphadiana.dashboard.backend." + name)
    canonical = importlib.import_module("alphadiana.evaluation_service." + name)
    assert legacy is canonical


def test_versioned_dashboard_exports_keep_exact_objects():
    legacy = importlib.import_module("alphadiana.dashboard.api")
    canonical = importlib.import_module("alphadiana.evaluation_service.api")
    assert legacy is canonical
    assert canonical.DASHBOARD_API_VERSION == 1
    assert all(
        getattr(legacy, name) is getattr(canonical, name) for name in legacy.__all__
    )


def test_legacy_patch_target_reaches_the_actual_job_manager(monkeypatch):
    from alphadiana.dashboard.backend import job_manager as legacy
    from alphadiana.evaluation_service import job_manager as canonical

    monkeypatch.setattr(legacy, "_SECRET_FIELD_NAMES", {"fixture_credential"})
    assert canonical._mask_secret_fields({"fixture_credential": "private"}) == {
        "fixture_credential": "***"
    }


def test_historical_model_pickle_lookup_resolves_canonical_class():
    from alphadiana.evaluation_service.models import JobStatus

    # Trusted protocol-0 GLOBAL reference using the supported pre-move path.
    restored = pickle.loads(b"calphadiana.dashboard.backend.models\nJobStatus\n.")
    assert restored is JobStatus
    original = JobStatus(job_id="job", run_id="run", status="interrupted")
    assert pickle.loads(pickle.dumps(original)) == original


def test_moved_services_preserve_root_and_resource_defaults(tmp_path, monkeypatch):
    import alphadiana
    from alphadiana.evaluation_service import api, sandbox_manager
    from alphadiana.evaluation_service.service import DashboardService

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
assert 'alphadiana.evaluation_service.job_manager' not in sys.modules
assert 'alphadiana.evaluation_service.analysis_jobs' not in sys.modules
assert 'alphacore_gui' not in sys.modules
assert 'alphaapollo' not in sys.modules
assert 'alphahebe' not in sys.modules
""",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
