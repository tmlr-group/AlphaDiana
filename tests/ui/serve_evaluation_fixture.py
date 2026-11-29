"""Serve Core's real dashboard with one controllable local job worker."""

import sys
from pathlib import Path

import uvicorn
from alphacore_gui.evaluation import app

import alphadiana


def main() -> None:
    """Start the installed GUI on loopback with a worker that waits for cancellation."""
    root, configs, port, expected_origin = sys.argv[1:]
    actual_origin = Path(alphadiana.__file__).resolve()
    if actual_origin != Path(expected_origin):
        raise RuntimeError(
            f"Fixture server loaded Diana from {actual_origin}, expected {expected_origin}"
        )
    print(f"Fixture server loaded Diana from {actual_origin}", flush=True)
    application = app.create_app(results_dir=Path(root), configs_dir=Path(configs))
    manager = application.state.service.job_manager

    def wait_for_cancel(job_id, _run_id, _request):
        manager._update_job(job_id, status="running")
        manager._cancel_events[job_id].wait()

    # The real dispatcher still owns admission, persistence, cancellation and drain.
    manager._run_job = wait_for_cancel
    uvicorn.run(application, host="127.0.0.1", port=int(port))


if __name__ == "__main__":
    main()
