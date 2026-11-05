"""Bounded external-adapter direct/service acceptance against an admitted endpoint.

This test-only adapter is loaded explicitly in each cold child. It never starts
or admits a model server. Protocol-fixture runs qualify the recipe only.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

PROMPT = "Return only the integer sum of 2 and 3."
EXPECTED = "5"
TASK_SECONDS = 180
SERVICE_SECONDS = 240
CLEANUP_SECONDS = 60
NAME = "server_acceptance_external"


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def profile(value):
    if set(value) != {"api_base", "model", "evidence_kind", "runtime_record"}:
        raise ValueError(
            "Profile requires exactly api_base, model, evidence_kind, runtime_record"
        )
    url = urlsplit(value["api_base"])
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or url.port is None
        or url.port == 0
        or url.path != "/v1"
        or url.query
        or url.fragment
        or url.username
        or url.password
    ):
        raise ValueError("An explicit loopback HTTP /v1 endpoint is required")
    if value["evidence_kind"] not in {"actual-model", "protocol-fixture"}:
        raise ValueError("Declare actual-model or protocol-fixture evidence")
    if value["evidence_kind"] == "actual-model" and url.port not in {19641, 19642}:
        raise ValueError(
            "The admitted actual-model endpoint must use port 19641 or 19642"
        )
    if not isinstance(value["model"], str) or not value["model"].strip():
        raise ValueError("An exact served model identity is required")
    record = Path(value["runtime_record"])
    if not record.is_absolute() or not record.is_file():
        raise ValueError("An absolute existing runtime admission record is required")
    runtime = json.loads(record.read_text())
    if value["evidence_kind"] == "actual-model" and (
        not isinstance(runtime, dict)
        or runtime.get("api_base") != value["api_base"]
        or runtime.get("model") != value["model"]
    ):
        raise ValueError(
            "Actual endpoint and model must match the runtime admission record"
        )
    return dict(value)


def installed_identity():
    result = {}
    for name in ("alphacore", "alphadiana"):
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.origin:
            raise RuntimeError(f"Missing installed provider: {name}")
        root = Path(spec.origin).resolve().parent
        if not root.is_relative_to(Path(sys.prefix).resolve()):
            raise RuntimeError(f"Provider {name} is outside the isolated environment")
        distribution = importlib.metadata.distribution(name)
        direct = json.loads(distribution.read_text("direct_url.json") or "null")
        if direct and direct.get("dir_info", {}).get("editable"):
            raise RuntimeError("Editable first-party providers are not accepted")
        result[name] = {
            "version": distribution.version,
            "origin": str(root),
            "files": {
                str(path.relative_to(root)): digest(path)
                for path in sorted(root.rglob("*"))
                if path.is_file()
                and "__pycache__" not in path.parts
                and path.suffix != ".pyc"
            },
        }
    for name in ("alphaapollo", "alphahebe"):
        if importlib.util.find_spec(name) is not None:
            raise RuntimeError(f"Standalone evaluation must exclude {name}")
    return result


def http_worker(request_file, response_file):
    request = json.loads(request_file.read_text())
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("DIANA_ACCEPTANCE_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError("The admitted loopback endpoint must not redirect")

    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(
        Request(request["url"], json.dumps(request["body"]).encode(), headers),
        timeout=TASK_SECONDS,
    ) as response:
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("Endpoint response exceeds the acceptance limit")
    dump(response_file, json.loads(raw))


def components(options, output):
    from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
    from alphadiana.harness.base import Agent, AgentResponse
    from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry

    calls = []

    class Data(Benchmark):
        def load_tasks(self, config):
            return [
                BenchmarkTask(
                    "external-addition",
                    PROMPT,
                    EXPECTED,
                    metadata={"private_canary": "evaluator-only"},
                )
            ]

        def public_task(self, task):
            return public_text_task(task)

    class Subject(Agent):
        def setup(self, config):
            pass

        def solve(self, task, sandbox=None):
            if task.ground_truth is not None or "private_canary" in task.metadata:
                raise AssertionError("Protected evaluator fields reached the subject")
            if calls:
                raise AssertionError(
                    "This one-attempt profile forbids another model request"
                )
            body = {
                "model": options["model"],
                "messages": [{"role": "user", "content": task.problem}],
                "temperature": 0,
                "seed": 0,
                "max_tokens": 512,
                "stream": False,
                "chat_template_kwargs": {"enable_thinking": False},
            }
            calls.append(body)
            request_file = output / "request.json"
            response_file = output / "response.json"
            dump(
                request_file,
                {"url": options["api_base"] + "/chat/completions", "body": body},
            )
            with (output / "http.log").open("wb") as log:
                # This stdlib-only HTTP worker spawns no descendants and stays
                # in the outer profile's owned process group. It must not
                # detach into a session that outer cancellation cannot reclaim.
                process = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(Path(__file__).resolve()),
                        "http-worker",
                        str(request_file),
                        str(response_file),
                    ],
                    timeout=TASK_SECONDS,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                )
            if process.returncode:
                raise RuntimeError("The endpoint worker failed; retain http.log")
            response = json.loads(response_file.read_text())
            if response.get("model") != options["model"]:
                raise ValueError(
                    "The response model differs from the admitted served identity"
                )
            choice = response["choices"][0]
            answer = choice["message"]["content"]
            if not isinstance(answer, str):
                raise ValueError("The endpoint returned no text answer")
            return AgentResponse(
                answer=answer,
                raw_output=answer,
                response_json=response,
                request_messages=body["messages"],
                token_usage=response.get("usage", {}),
                finish_reason=choice.get("finish_reason", ""),
            )

    try:
        AgentRegistry.get(NAME)
    except KeyError:
        pass
    else:
        raise RuntimeError(
            "Adapter unexpectedly registered before explicit child bootstrap"
        )
    AgentRegistry.register(NAME, Subject)
    BenchmarkRegistry.register(NAME, Data)
    return calls


def normalized_result(path):
    from alphadiana.results.artifacts import Artifacts

    rows = Artifacts(path).records(latest=False)
    if len(rows) != 1:
        raise AssertionError("Expected exactly one durable result")
    row = rows[0]
    if not (
        row["score_status"] == "valid_scored"
        and row["correct"] is True
        and row["score"] == 1
    ):
        raise AssertionError(
            "The actual fixture answer did not pass the independent scorer"
        )
    return {
        key: row[key]
        for key in (
            "task_id",
            "sample_index",
            "predicted",
            "correct",
            "score",
            "score_status",
        )
    }


def child(mode, options, output):
    import alphadiana as ad
    from alphadiana.evaluation_service.models import CreateJobRequest
    from alphadiana.evaluation_service.service import DashboardService

    output.mkdir(parents=True, exist_ok=False)
    before = installed_identity()
    report = {
        "status": "running",
        "mode": mode,
        "evidence_kind": options["evidence_kind"],
        "model": options["model"],
        "runtime_record_sha256": digest(options["runtime_record"]),
        "recipe_sha256": digest(__file__),
        "installed_before": before,
    }
    started = time.monotonic()
    try:
        calls = components(options, output)
        if mode == "direct":
            runner = ad.runner(
                output_dir=str(output / "results"),
                run_id="endpoint",
                num_samples=1,
                max_concurrent=1,
                task_retries=0,
            )
            kwargs = {
                "agent": ad.agent(NAME, version="server-profile-v1"),
                "data": ad.dataset(NAME),
                "scorer": ad.scorer.create("numeric"),
            }
            result = runner.compute(**kwargs)
            path = result.path
            before_resume = path.read_bytes()
            first = normalized_result(path)
            runner.compute(**kwargs)
        else:
            service = DashboardService(
                output / "results",
                output / "configs",
                dotenv_path=output / "unused.env",
            )
            deadline = started + SERVICE_SECONDS

            def wait(job):
                while time.monotonic() < deadline:
                    current = service.get_job(job.job_id)
                    if current.worker_state == "drained":
                        if current.status != "completed":
                            raise AssertionError(
                                "Service evaluation failed; retain service logs"
                            )
                        return current
                    time.sleep(0.02)
                raise TimeoutError("Service profile exceeded its whole-job deadline")

            try:
                request = CreateJobRequest(
                    run_id="endpoint",
                    agent_name=NAME,
                    agent_version="server-profile-v1",
                    benchmark_name=NAME,
                    scorer_name="numeric",
                    task_retries=0,
                    num_samples=1,
                    max_concurrent=1,
                )
                job = wait(service.create_job(request))
                if service.get_run_config(job.run_id).get("task_retries") != 0:
                    raise AssertionError(
                        "Service did not retain the no-retry execution policy"
                    )
                report["service_task_retries"] = 0
                path = output / "results/endpoint.jsonl"
                before_resume = path.read_bytes()
                first = normalized_result(path)
                wait(service.resume_job(job.job_id))
                report["service_worker_drained"] = True
            finally:
                service.close(timeout=CLEANUP_SECONDS)
        if path.read_bytes() != before_resume or len(calls) != 1:
            raise AssertionError(
                "Completed resume mutated results or made another request"
            )
        analysis = ad.analyzer(path).compute()
        summary = analysis["analyses"]["execution"]["tables"]["performance"]
        if len(summary) != 1 or any(
            summary[0][key] != 1
            for key in ("requested", "observed", "scored", "correct", "num_samples")
        ):
            raise AssertionError(
                "Analyzer denominators do not describe exactly one correct sample"
            )
        report["analysis_counts"] = {
            key: summary[0][key]
            for key in ("requested", "observed", "scored", "correct", "num_samples")
        }
        dump(output / "analysis.json", analysis)
        report.update(
            status="passed",
            result=first,
            model_requests=1,
            resume_model_requests=0,
            result_sha256=digest(path),
            analysis_sha256=digest(output / "analysis.json"),
        )
    except BaseException as error:
        report.update(status="failed", error_type=type(error).__name__)
        raise
    finally:
        report["elapsed_seconds"] = time.monotonic() - started
        report["installed_after"] = installed_identity()
        report["installed_unchanged"] = before == report["installed_after"]
        if not report["installed_unchanged"]:
            report["status"] = "failed_provider_mutation"
        dump(output / "receipt.json", report)
    if report["status"] != "passed":
        raise AssertionError("Provider identity changed")


def compare(options, output):
    from alphacore.execution.owned_process import run_process_group

    output.mkdir(parents=True, exist_ok=False)
    installed_identity()
    dump(output / "profile.json", options)
    reports = {}
    receipt = {
        "status": "running",
        "evidence_kind": options["evidence_kind"],
        "scope": "Two cold-child evaluations, one request each; durable resume and direct/service equivalence. Not native capture, cancellation, GPU admission or full issue acceptance.",
        "profile_sha256": digest(output / "profile.json"),
        "recipe_sha256": digest(__file__),
    }
    try:
        for mode in ("direct", "service"):
            with (output / (mode + ".log")).open("wb") as log:
                process = run_process_group(
                    [
                        sys.executable,
                        "-I",
                        str(Path(__file__).resolve()),
                        "child",
                        mode,
                        str(output / "profile.json"),
                        str(output / mode),
                    ],
                    timeout=SERVICE_SECONDS,
                    terminate_grace=CLEANUP_SECONDS,
                    cleanup_timeout=CLEANUP_SECONDS,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                )
            if process.returncode:
                raise RuntimeError(f"{mode} child failed; retain its receipt and log")
            reports[mode] = json.loads((output / mode / "receipt.json").read_text())
        for key in ("result", "analysis_counts"):
            if reports["direct"][key] != reports["service"][key]:
                raise AssertionError(
                    "Direct and service normalized result semantics differ"
                )
        receipt.update(status="passed", model_requests=2)
    except BaseException as error:
        receipt.update(status="failed", error_type=type(error).__name__)
        raise
    finally:
        receipt["children"] = {
            mode: digest(output / mode / "receipt.json")
            for mode in ("direct", "service")
            if (output / mode / "receipt.json").is_file()
        }
        dump(output / "receipt.json", receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("compare")
    run.add_argument("profile", type=Path)
    run.add_argument("output", type=Path)
    worker = sub.add_parser("child")
    worker.add_argument("mode", choices=("direct", "service"))
    worker.add_argument("profile", type=Path)
    worker.add_argument("output", type=Path)
    http = sub.add_parser("http-worker")
    http.add_argument("request", type=Path)
    http.add_argument("response", type=Path)
    args = parser.parse_args()
    if args.command == "http-worker":
        http_worker(args.request, args.response)
    else:
        options = profile(json.loads(args.profile.read_text()))
        output = args.output.resolve()
        if args.command == "child":
            child(args.mode, options, output)
        else:
            compare(options, output)


if __name__ == "__main__":
    main()
