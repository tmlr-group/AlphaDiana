"""Freeze source, runtime, assets and settings before dispatching any model request."""

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
import zipfile
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_identity():
    folder = Path(__file__).parent
    return {path.name: sha(path) for path in sorted(folder.glob("*.py"))}


RECIPE_SHA256 = "c084169d3190bb011002c7db353fc1b23e264d02ab5addc2a2f5977e239eb3c7"


def validate(protocol, deployment):
    # This is a declared, bounded qualification, not a general workload DSL.
    if protocol["schema"] != "diana.serving-workload.v1" or protocol[
        "fixed_phases"
    ] != [1, 2, 2, 1]:
        raise ValueError("unsupported qualification protocol")
    if protocol["requests_per_phase"] != 24 or protocol["output_tokens"] != [16, 64]:
        raise ValueError("fixed workload has changed; publish a new protocol")
    if protocol["connect_retries"] != 0 or protocol["client_retries"] != 0:
        raise ValueError("this protocol forbids hidden request retries")
    if (
        protocol["limits"]["model_requests"] > 160
        or protocol["limits"]["requested_output_tokens"] > 7000
    ):
        raise ValueError("qualification budget exceeds the approved envelope")
    encoded = json.dumps(protocol, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != RECIPE_SHA256:
        raise ValueError("qualification recipe changed; define a new protocol identity")
    ports = [deployment["gateway_port"], *deployment["engine_ports"]]
    if (
        len(ports) != 3
        or len(set(ports)) != 3
        or any(type(p) is not int or not 1024 < p < 65536 for p in ports)
    ):
        raise ValueError("three distinct unprivileged loopback ports are required")
    for key in ("engine_executable", "hub_cache", "asset_directory", "serving_wheel"):
        if (
            not Path(deployment[key]).is_absolute()
            or not Path(deployment[key]).exists()
        ):
            raise ValueError(f"{key} must name an existing absolute path")
    if not deployment["engine_model"].endswith("@qualification"):
        raise ValueError("this profile requires the local qualification model")
    required = {
        "gateway_port",
        "engine_ports",
        "engine_executable",
        "hub_cache",
        "asset_directory",
        "serving_wheel",
        "engine_model",
        "weights_sha256",
        "runtime_identity",
        "core_commit",
        "model_description",
    }
    if set(deployment) != required:
        raise ValueError("deployment has missing or unknown fields")
    if deployment["engine_model"] != "fixture/tiny-llama@qualification":
        raise ValueError("unexpected local model identity")
    cache = Path(deployment["hub_cache"]) / "models--fixture--tiny-llama"
    revision = (cache / "refs/qualification").read_text().strip()
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("invalid local Hub revision")
    if (cache / "snapshots" / revision).resolve() != Path(
        deployment["asset_directory"]
    ).resolve():
        raise ValueError("model Hub reference does not resolve to declared assets")


def runtime_identity(deployment):
    import alphacore_serving

    root = Path(alphacore_serving.__file__).parent
    files = {}
    with zipfile.ZipFile(deployment["serving_wheel"]) as wheel:
        for entry in wheel.namelist():
            if entry.startswith("alphacore_serving/") and entry.endswith(".py"):
                data = wheel.read(entry)
                installed = root / Path(entry).relative_to("alphacore_serving")
                if installed.read_bytes() != data:
                    raise ValueError(
                        "installed serving code does not match the declared wheel"
                    )
                files[entry] = hashlib.sha256(data).hexdigest()
    assets = {
        p.name: sha(p)
        for p in sorted(Path(deployment["asset_directory"]).iterdir())
        if p.is_file()
    }
    if assets["model.safetensors"] != deployment["weights_sha256"]:
        raise ValueError("model weights differ from the declared identity")
    executable = Path(deployment["engine_executable"])
    engine_python = executable.parent / "python"
    version_query = 'import importlib.metadata,json;print(json.dumps({x:importlib.metadata.version(x) for x in ["transformers","torch","tokenizers"]}))'
    versions = json.loads(
        subprocess.check_output(
            [str(engine_python), "-I", "-c", version_query], text=True
        )
    )
    return {
        "serving_wheel_sha256": sha(deployment["serving_wheel"]),
        "serving_files": files,
        "assets": assets,
        "engine_entrypoint_sha256": sha(executable),
        "engine_python_sha256": sha(engine_python.resolve()),
        "engine_versions": versions,
        "measurement_python": sys.version,
        "platform": platform.platform(),
        "measurement_packages": {
            x: importlib.metadata.version(x)
            for x in ("httpx", "uvicorn", "psutil", "alphacore-serving")
        },
    }


def freeze(protocol_path, deployment_path, output):
    protocol = json.loads(protocol_path.read_text())
    deployment = json.loads(deployment_path.read_text())
    validate(protocol, deployment)
    if sys.platform != "darwin":
        raise ValueError("this qualification is declared only for native macOS")
    runtime = runtime_identity(deployment)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest = {
        "protocol": protocol,
        "deployment": deployment,
        "source": source_identity(),
        "source_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
        "completion_contract": {
            "fixed": "four ordered phases [1,2,2,1], 24 completed streams each, 12 per tenant; both independent engines serve the two-engine phases",
            "autoscaling": "separate identical 24-request burst with 1-to-2 trigger and idle removal; report trigger-to-ready and second-engine work even when startup misses burst; no speedup requirement",
            "probes": "separate queue saturation/rejection, deadline failure, first-content cancellation, and draining while active; preserve every terminal category",
            "cleanup": "every phase has empty replica pool and completed durable reconciliation; no sampler errors; inspect retained process receipts for liveness",
            "claims": "descriptive two-repeat fixed-pool comparison and single autoscaling observation only; SLOs classify goodput, not tuned pass thresholds",
        },
        "runtime": runtime,
        "measurement_definition": {
            "ttft": "client request start to first nonempty content delta",
            "tpot": "(last nonempty delta time - first nonempty delta time)/(server completion_tokens - 1); client-visible output-normalized latency, not engine token instrumentation",
            "p95": "nearest rank; no interpolation or population confidence claim",
            "throughput": "successful requests or server-reported output tokens / burst start-to-last-terminal elapsed",
            "fairness": "per-tenant successes, token totals, P95 delays and Jain indices; Core fairness is request-based",
            "startup": "owned allocation, load, model-list admission and actual one-token warmup",
            "resource_cost": "20ms sampled owned engine/supervisor plus gateway-controller RSS and CPU; startup/drain included separately from burst",
            "unsupported": protocol["telemetry"],
        },
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (output / "manifest.sha256").write_text(sha(output / "manifest.json") + "\n")
    return manifest


def verify(output):
    if (
        sha(output / "manifest.json")
        != (output / "manifest.sha256").read_text().strip()
    ):
        raise ValueError("frozen manifest seal mismatch")
    manifest = json.loads((output / "manifest.json").read_text())
    validate(manifest["protocol"], manifest["deployment"])
    if (
        source_identity() != manifest["source"]
        or runtime_identity(manifest["deployment"]) != manifest["runtime"]
    ):
        raise ValueError(
            "frozen code/runtime/assets differ; create a new protocol directory"
        )
    return manifest
