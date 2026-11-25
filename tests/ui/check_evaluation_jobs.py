"""Explore the installed Core GUI and require both job logs to be reached."""

import argparse
import json
import os
import socket
import subprocess
import sys
import sysconfig
import time
from contextlib import contextmanager
from pathlib import Path
from urllib import request

import alphadiana
from alphadiana.services.evaluation import models

JOB_IDS = ("fixture-one", "fixture-two")
CANCEL_RUN = "fixture-cancel"


def loopback_port() -> int:
    """Find an available local port for a child process."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def process(command: list[str], log: Path, env: dict[str, str]):
    """Keep process logs and stop the child after success or failure."""
    with log.open("w", encoding="utf-8") as stream:
        child = subprocess.Popen(
            command,
            cwd=log.parent,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
        )
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


def wait_for(url: str, child: subprocess.Popen) -> object:
    """Wait for a known endpoint while its owner remains alive."""
    opener = request.build_opener(request.ProxyHandler({}))
    deadline = time.monotonic() + 20
    while child.poll() is None and time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=2) as response:
                return json.load(response)
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Service did not become ready at {url}")


def seed_jobs(root: Path, wrong_log: bool) -> None:
    """Create two saved jobs with separate, distinguishable logs."""
    logs = root / ".job_logs"
    logs.mkdir(parents=True)
    jobs = [
        models.JobStatus(
            job_id=job_id, run_id=job_id, status="completed", worker_state="drained"
        )
        for job_id in JOB_IDS
    ]
    (root / ".jobs.json").write_text(
        json.dumps([job.model_dump() for job in jobs]),
        encoding="utf-8",
    )
    for job in jobs:
        owner = JOB_IDS[1] if wrong_log and job.job_id == JOB_IDS[0] else job.job_id
        (logs / f"{job.job_id}.log").write_text(
            f"Recorded output for {owner}\n", encoding="utf-8"
        )


def check_trace(trace: Path, tool: str, output: Path, wrong_log: bool) -> None:
    """Require observed states and retain their screenshots."""
    trace_json = output / "trace.jsonl"
    with trace_json.open("w", encoding="utf-8") as log:
        subprocess.run(
            [tool, "trace", str(trace), "--json"], stdout=log, check=True, timeout=30
        )
    matched = {}
    reloads = 0
    actions = 0
    violations = []
    seen_cancelled = None
    selected = None
    with trace_json.open(encoding="utf-8") as states:
        for line in states:
            state = json.loads(line)
            meta = state["metadata"]
            action = meta["action"]
            actions += action is not None
            reloads += action == "Reload"
            if action == "Reload":
                selected = None
            elif isinstance(action, dict) and "Custom" in action:
                custom = action["Custom"]
                if custom["name"] == "openJobLog":
                    (selected,) = custom["arguments"]
                elif custom["name"] == "closeJobLog":
                    selected = None
            if meta["violations"]:
                violations.append(state["index"])
            for snapshot in meta["snapshots"]:
                if snapshot["name"] != "jobView":
                    continue
                view = snapshot["value"]
                if view["cancelled"] and seen_cancelled is None:
                    seen_cancelled = state["index"]
                if view["shown"] and selected and view["title"] != f"Logs: {selected}":
                    raise SystemExit(
                        f"Selected {selected}, but saw {view['title']} in state {state['index']}"
                    )
                for job_id in JOB_IDS:
                    if (
                        reloads
                        and view["shown"]
                        and selected == job_id
                        and (view["title"], view["log"])
                        == (f"Logs: {job_id}", f"Recorded output for {job_id}")
                    ):
                        matched.setdefault(job_id, state["index"])
    if wrong_log:
        if not violations:
            raise SystemExit("Expected a property violation in the saved trace")
        screenshot_states = [violations[0]]
    else:
        if violations or matched.keys() != set(JOB_IDS) or seen_cancelled is None:
            raise SystemExit(
                f"Incomplete UI coverage. Logs: {matched!r}. Cancelled: {seen_cancelled}."
            )
        screenshot_states = [*matched.values(), seen_cancelled]
    for index in screenshot_states:
        subprocess.run(
            [
                tool,
                "trace",
                str(trace),
                "--state",
                str(index),
                "--screenshots",
                str(output / "screenshots"),
            ],
            check=True,
            timeout=30,
            stdout=subprocess.DEVNULL,
        )
    (output / "coverage.json").write_text(
        json.dumps(
            {
                "actions": actions,
                "reloads": reloads,
                "logs_after_reload": matched,
                "cancelled_state": seen_cancelled,
                "violations": violations,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main() -> None:
    """Run the exploration against an isolated CPU workspace and save the trace."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bombadil", required=True, type=Path)
    parser.add_argument("--chrome", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--wrong-log", action="store_true")
    args = parser.parse_args()
    diana_origin = Path(alphadiana.__file__).resolve()
    site_packages = Path(sysconfig.get_path("purelib")).resolve()
    if not (
        sys.flags.isolated
        and sys.prefix != sys.base_prefix
        and diana_origin.is_relative_to(site_packages)
    ):
        parser.error("Run this file with the candidate wheel's Python and -I")
    output = args.output.resolve()
    output.mkdir(parents=True)
    root = output / "results"
    seed_jobs(root, args.wrong_log)
    home = output / "home"
    home.mkdir()
    env = {
        name: os.environ[name]
        for name in ("PATH", "LANG", "LC_ALL")
        if name in os.environ
    }
    env.update(HOME=str(home), NO_PROXY="127.0.0.1,localhost")
    port = loopback_port()
    base = f"http://127.0.0.1:{port}"
    config = output / "configs"
    config.mkdir()
    server = [
        sys.executable,
        "-I",
        "-B",
        str(Path(__file__).with_name("serve_evaluation_fixture.py")),
        str(root),
        str(config),
        str(port),
        str(diana_origin),
    ]
    with process(server, output / "server.log", env) as child:
        rows = wait_for(f"{base}/api/jobs", child)
        if {row["job_id"] for row in rows} != set(JOB_IDS):
            raise RuntimeError(f"Core did not reopen both fixture jobs: {rows!r}")
        # Submit through the supported Core HTTP API. The browser cancels this job.
        submission = request.Request(
            f"{base}/api/jobs",
            method="POST",
            data=json.dumps(
                models.CreateJobRequest(
                    run_id=CANCEL_RUN,
                    agent_name="direct_llm",
                    benchmark_name="aime",
                ).model_dump()
            ).encode(),
            headers={"Origin": base, "Content-Type": "application/json"},
        )
        with request.build_opener(request.ProxyHandler({})).open(
            submission, timeout=5
        ) as response:
            if response.status != 201:
                raise RuntimeError(f"Job submission returned HTTP {response.status}")
            job_id = json.load(response)["job_id"]
        debugger = loopback_port()
        chrome = [
            str(args.chrome.resolve()),
            "--headless",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--remote-debugging-address=127.0.0.1",
            f"--remote-debugging-port={debugger}",
            f"--user-data-dir={output / 'browser'}",
            f"{base}/jobs",
        ]
        remote = f"http://127.0.0.1:{debugger}"
        with process(chrome, output / "browser.log", env) as browser:
            wait_for(f"{remote}/json/version", browser)
            trace = output / "trace.bin"
            tool = str(args.bombadil.resolve())
            command = [
                tool,
                "browser",
                "test-external",
                "--remote-debugger",
                remote,
                "--width",
                "1440",
                "--height",
                "950",
                "--output-path",
                str(trace),
                "--exit-on-violation",
                "--time-limit",
                "30s",
                f"{base}/jobs",
                str(Path(__file__).with_name("evaluation_jobs.ts").resolve()),
            ]
            spec_log = output / "bombadil.log"
            with spec_log.open("w", encoding="utf-8") as log:
                result = subprocess.run(
                    command,
                    cwd=output,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=False,
                    timeout=60,
                )
        if not args.wrong_log and result.returncode == 0:
            job = wait_for(f"{base}/api/jobs/{job_id}", child)
            if (job["status"], job["worker_state"]) != ("cancelled", "drained"):
                raise RuntimeError(
                    f"Cancellation did not drain the submitted job: {job!r}"
                )
            persisted = json.loads((root / ".jobs.json").read_text(encoding="utf-8"))
            (saved,) = (row for row in persisted if row["job_id"] == job_id)
            if (saved["status"], saved["worker_state"]) != ("cancelled", "drained"):
                raise RuntimeError(f"Cancellation was not persisted: {saved!r}")
            if any(
                row["status"] != "completed"
                for row in persisted
                if row["job_id"] in JOB_IDS
            ):
                raise RuntimeError("Cancelling the submitted job changed another job")
    if args.wrong_log:
        if (
            not result.returncode
            or "logBelongsToSelectedJob was violated"
            not in spec_log.read_text(encoding="utf-8")
        ):
            raise SystemExit(
                f"Wrong-log control did not report the expected violation. See {spec_log}."
            )
    elif result.returncode:
        raise SystemExit(f"Browser exploration failed. See {spec_log}.")
    check_trace(trace, tool, output, args.wrong_log)
    if not args.wrong_log:
        with process(server, output / "reopen.log", env) as child:
            reopened = wait_for(f"{base}/api/jobs/{job_id}", child)
        if reopened != job:
            raise RuntimeError(
                f"Reopened job differs from the drained job: {reopened!r}"
            )
        (output / "reopened_job.json").write_text(
            json.dumps(reopened, indent=2) + "\n", encoding="utf-8"
        )
    print(
        f"Driver and server loaded Diana from {diana_origin}. Browser evidence: {output}"
    )


if __name__ == "__main__":
    main()
