"""Run the frozen profile with explicit Core lifecycle and real loopback HTTP."""

import asyncio
import json
import os
import socket
import time

import httpx
import uvicorn
from alphacore_serving.control import Controller
from alphacore_serving.gateway import GatewayLimits, create_app
from alphacore_serving.persistent import SupervisedProcessResource
from alphacore_serving.pool import ModelIdentity, Replica, Tenant

from .metrics import percentile, summarize
from .observer import MeasuredPool, StableApp, resource_summary, sample
from .transport import request


class Budget:
    def __init__(self, limits):
        self.limits = limits
        self.events = []
        self.tokens = 0

    async def before_dispatch(self, outgoing):
        if outgoing.method != "POST":
            return
        payload = json.loads(outgoing.content)
        tokens = payload["max_tokens"]
        if (
            len(self.events) >= self.limits["model_requests"]
            or self.tokens + tokens > self.limits["requested_output_tokens"]
        ):
            raise RuntimeError("Frozen model dispatch budget exhausted")
        self.tokens += tokens
        self.events.append(
            {"time": time.monotonic(), "url": str(outgoing.url), "payload": payload}
        )


class Experiment:
    def __init__(self, manifest, output):
        self.manifest = manifest
        self.protocol = manifest["protocol"]
        self.deployment = manifest["deployment"]
        self.output = output
        self.app = StableApp()
        self.budget = Budget(self.protocol["limits"])
        self.phases = []

    def payload(self, index, tokens=None):
        p = self.protocol
        # Each tenant receives the same short/long mix, independently of index parity.
        kind = (index // len(p["tenants"])) % len(p["output_tokens"])
        return {
            "model": "tiny-cpu",
            "messages": [{"role": "user", "content": p["prompts"][kind]}],
            "max_tokens": tokens or p["output_tokens"][kind],
            "temperature": p["temperature"],
            "seed": p["seed"],
            "stream": True,
            "stream_options": {"include_usage": True},
        }

    async def phase(self, name, count, kind="fixed"):
        p, d = self.protocol, self.deployment
        directory = self.output / name
        directory.mkdir(mode=0o700)
        pool = MeasuredPool(
            {
                t: Tenant(p["tenant_active_limit"], p["tenant_queue_limit"])
                for t in p["tenants"]
            },
            max_queued=p["probes"]["saturation_queue_limit"]
            if kind == "saturation"
            else p["global_queue_limit"],
        )
        pool.observations = []
        resources, samples, lifecycle, records = [], [], [], []
        stop = asyncio.Event()
        client = httpx.AsyncClient(
            timeout=p["request_seconds"] + 5,
            trust_env=False,
            event_hooks={"request": [self.budget.before_dispatch]},
        )
        try:
            controller = Controller(pool, client, journal=directory / "journal")
        except BaseException:
            await client.aclose()
            raise
        identity = ModelIdentity(
            d["engine_model"], d["weights_sha256"], d["runtime_identity"]
        )
        request_seconds = (
            p["probes"]["deadline_seconds"]
            if kind == "deadline"
            else p["request_seconds"]
        )
        self.app.app = create_app(
            pool,
            {"tiny-cpu": identity},
            {t + "-local-key": t for t in p["tenants"]},
            client,
            limits=GatewayLimits(
                request_seconds=request_seconds, connect_retries=p["connect_retries"]
            ),
        )

        async def join(number):
            port = d["engine_ports"][number - 1]
            engine_name = f"engine-{number}"
            environment = {
                **os.environ,
                "HF_HUB_CACHE": d["hub_cache"],
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "OMP_NUM_THREADS": "1",
                "TOKENIZERS_PARALLELISM": "false",
            }
            resource = SupervisedProcessResource(
                controller.journal.resources / engine_name,
                [
                    d["engine_executable"],
                    "serve",
                    d["engine_model"],
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--device",
                    "cpu",
                    "--dtype",
                    "float32",
                    "--attn-implementation",
                    "eager",
                    "--default-seed",
                    str(p["seed"]),
                ],
                log_path=directory / f"{engine_name}.log",
                env=environment,
                stop_seconds=2,
            )
            resources.append(resource)
            event = {
                "operation": "join",
                "replica": engine_name,
                "started": time.monotonic(),
            }
            lifecycle.append(event)
            try:
                await controller.join(
                    Replica(
                        engine_name,
                        f"http://127.0.0.1:{port}/v1",
                        identity,
                        capacity=p["replica_capacity"],
                    ),
                    resource,
                    timeout=p["limits"]["startup_seconds"],
                )
                event["outcome"] = "ready"
            finally:
                event["seconds"] = time.monotonic() - event["started"]

        async def remove(engine_name):
            event = {
                "operation": "remove",
                "replica": engine_name,
                "started": time.monotonic(),
                "before": pool.snapshot(),
            }
            lifecycle.append(event)
            try:
                await controller.remove(
                    engine_name, timeout=p["limits"]["drain_seconds"]
                )
                event["outcome"] = "removed"
            finally:
                event["seconds"] = time.monotonic() - event["started"]
                event["after"] = pool.snapshot()

        async def auto_scale(work_done):
            threshold = None
            while not work_done.is_set():
                queued = sum(t["queued"] for t in pool.snapshot()["tenants"].values())
                if queued >= p["autoscaling"]["queued_threshold"]:
                    threshold = threshold or time.monotonic()
                    if (
                        time.monotonic() - threshold
                        >= p["autoscaling"]["sustained_seconds"]
                    ):
                        lifecycle.append(
                            {
                                "operation": "autoscale_trigger",
                                "time": time.monotonic(),
                                "queued": queued,
                            }
                        )
                        await join(2)
                        await work_done.wait()
                        await asyncio.sleep(p["autoscaling"]["idle_seconds"])
                        await remove("engine-2")
                        return
                else:
                    threshold = None
                await asyncio.sleep(p["resource_sample_seconds"])
            lifecycle.append(
                {"operation": "autoscale_no_trigger", "time": time.monotonic()}
            )

        phase_result = {
            "name": name,
            "kind": kind,
            "replicas": count,
            "records": records,
            "lifecycle": lifecycle,
            "admission": pool.observations,
            "samples": samples,
        }
        self.phases.append(phase_result)
        sampler = asyncio.create_task(
            sample(pool, resources, stop, samples, p["resource_sample_seconds"])
        )
        try:
            await controller.recover()
            for number in range(1, count + 1):
                await join(number)
            url = f"http://127.0.0.1:{d['gateway_port']}/v1"
            async with httpx.AsyncClient(
                timeout=p["request_seconds"] + 5, trust_env=False
            ) as caller:
                start = time.monotonic()
                phase_result["burst_started"] = start
                work_done = asyncio.Event()
                scaler = (
                    asyncio.create_task(auto_scale(work_done))
                    if kind == "autoscale"
                    else None
                )
                try:
                    if kind in ("cancel", "drain"):
                        first = asyncio.Event()
                        task = asyncio.create_task(
                            request(
                                caller,
                                url,
                                p["tenants"][0],
                                name + "-0",
                                self.payload(
                                    0,
                                    p["probes"][
                                        "cancellation_tokens"
                                        if kind == "cancel"
                                        else "drain_tokens"
                                    ],
                                ),
                                cancel=kind == "cancel",
                                first_content=first,
                                records=records,
                            )
                        )
                        try:
                            if kind == "drain":
                                await asyncio.wait_for(
                                    first.wait(), p["request_seconds"]
                                )
                                phase_result["active_at_drain"] = pool.snapshot()[
                                    "replicas"
                                ]["engine-1"]["active"]
                                await remove("engine-1")
                            await task
                        finally:
                            if not task.done():
                                task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                    else:
                        number = (
                            p["probes"][kind + "_requests"]
                            if kind in ("saturation", "deadline")
                            else p["requests_per_phase"]
                        )
                        pending = [
                            asyncio.create_task(
                                request(
                                    caller,
                                    url,
                                    p["tenants"][i % len(p["tenants"])],
                                    f"{name}-{i}",
                                    self.payload(
                                        i,
                                        64
                                        if kind in ("saturation", "deadline")
                                        else None,
                                    ),
                                    records=records,
                                )
                            )
                            for i in range(number)
                        ]
                        try:
                            await asyncio.gather(*pending)
                        finally:
                            for task in pending:
                                if not task.done():
                                    task.cancel()
                            await asyncio.gather(*pending, return_exceptions=True)
                    phase_result["summary"] = summarize(
                        records, time.monotonic() - start, p["slo"], p["tenants"]
                    )
                except BaseException:
                    if scaler and not scaler.done():
                        scaler.cancel()
                    raise
                finally:
                    phase_result["burst_ended"] = time.monotonic()
                    work_done.set()
                    if scaler:
                        outcomes = await asyncio.gather(scaler, return_exceptions=True)
                        if isinstance(outcomes[0], BaseException):
                            phase_result["autoscaler_error"] = repr(outcomes[0])
                            if not isinstance(outcomes[0], asyncio.CancelledError):
                                raise outcomes[0]
        finally:
            try:
                await controller.reconcile(
                    desired=set(), timeout=p["limits"]["drain_seconds"]
                )
                phase_result["final_pool"] = pool.snapshot()
                controller.close()
                phase_result["cleanup"] = "complete"
            finally:
                await client.aclose()
                stop.set()
                sampler_result = await asyncio.gather(sampler, return_exceptions=True)
                if isinstance(sampler_result[0], BaseException):
                    phase_result["sampling_error"] = repr(sampler_result[0])
                phase_result["resources"] = resource_summary(samples)
                phase_result["queue_wait"] = {
                    tenant: {
                        "observations": len(
                            rows := [
                                row
                                for row in pool.observations
                                if row["tenant"] == tenant
                            ]
                        ),
                        "p95_seconds": percentile(
                            [row["wait_seconds"] for row in rows]
                        ),
                        "failed": sum(row["outcome"] == "failed" for row in rows),
                    }
                    for tenant in p["tenants"]
                }
                if kind == "autoscale":
                    trigger = next(
                        (e for e in lifecycle if e["operation"] == "autoscale_trigger"),
                        None,
                    )
                    ready = next(
                        (
                            e
                            for e in lifecycle
                            if e["operation"] == "join"
                            and e["replica"] == "engine-2"
                            and e.get("outcome") == "ready"
                        ),
                        None,
                    )
                    phase_result["autoscaling_assessment"] = {
                        "trigger_to_ready_seconds": ready["started"]
                        + ready["seconds"]
                        - trigger["time"]
                        if trigger and ready
                        else None,
                        "engine_2_completed_burst_requests": sum(
                            r["outcome"] == "completed" and r["replica"] == "engine-2"
                            for r in records
                        ),
                        "ready_before_burst_end": bool(
                            ready
                            and ready["started"] + ready["seconds"]
                            <= phase_result.get("burst_ended", 0)
                        ),
                    }
                if "burst_started" in phase_result and "burst_ended" in phase_result:
                    phase_result["burst_resources"] = resource_summary(
                        [
                            row
                            for row in samples
                            if phase_result["burst_started"]
                            <= row["time"]
                            <= phase_result["burst_ended"]
                        ]
                    )
                (directory / "result.json").write_text(
                    json.dumps(phase_result, indent=2) + "\n"
                )
                (self.output / "dispatches.json").write_text(
                    json.dumps(self.budget.events, indent=2) + "\n"
                )

    async def run(self):
        server_socket = socket.socket()
        server_socket.bind(("127.0.0.1", self.deployment["gateway_port"]))
        server_socket.listen(128)
        config = uvicorn.Config(
            self.app,
            log_level="warning",
            access_log=False,
            lifespan="off",
            timeout_graceful_shutdown=5,
        )
        server = uvicorn.Server(config)
        serving = asyncio.create_task(server.serve(sockets=[server_socket]))
        try:
            while not server.started:
                if serving.done():
                    await serving
                    raise RuntimeError("gateway failed to start")
                await asyncio.sleep(0.01)
            for index, count in enumerate(self.protocol["fixed_phases"]):
                await self.phase(f"fixed-{index + 1}-{count}-replicas", count)
            await self.phase("autoscale", 1, "autoscale")
            for name in ("saturation", "deadline", "cancel", "drain"):
                await self.phase(name, 1, name)
        finally:
            server.should_exit = True
            await serving
            server_socket.close()
