"""Legacy ASGI entry point; the application is implemented in AlphaCore GUI."""

from pathlib import Path
from alphacore_gui.evaluation.app import create_app
from alphadiana.dashboard.api import default_dashboard_paths

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RESULTS_DIR, CONFIGS_DIR = default_dashboard_paths()
app = create_app(results_dir=RESULTS_DIR, configs_dir=CONFIGS_DIR)
analysis_jobs = app.state.analysis_jobs
