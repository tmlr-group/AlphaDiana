"""Passive admission and PID/creation-time resource observations."""

import asyncio
import contextvars
import json
import os
import time

import psutil
from alphacore_serving.pool import Pool

REQUEST_ID = contextvars.ContextVar("diana_request", default="unattributed")


class MeasuredPool(Pool):
    async def acquire(
        self, tenant, identity, deadline, excluded=frozenset(), affinity=None
    ):
        start = time.monotonic()
        entry = {"id": REQUEST_ID.get(), "tenant": tenant, "start": start}
        try:
            options = {} if affinity is None else {"affinity": affinity}
            replica = await super().acquire(
                tenant, identity, deadline, excluded, **options
            )
            entry.update(outcome="granted", replica=replica.name)
            return replica
        except BaseException as error:
            entry.update(outcome="failed", error=f"{type(error).__name__}: {error}")
            raise
        finally:
            entry["wait_seconds"] = time.monotonic() - start
            self.observations.append(entry)


class StableApp:
    """Replace phase configuration only between drained phases; endpoint stays fixed."""

    app = None

    async def __call__(self, scope, receive, send):
        headers = dict(scope.get("headers", []))
        token = REQUEST_ID.set(
            headers.get(b"x-diana-request", b"unattributed").decode()
        )
        try:
            await self.app(scope, receive, send)
        finally:
            REQUEST_ID.reset(token)


async def sample(pool, resources, stop, samples, interval):
    while not stop.is_set():
        processes, errors = [], []
        identities = [
            (os.getpid(), psutil.Process().create_time(), "gateway-controller")
        ]
        for resource in resources:
            path = resource.directory / "status.json"
            if not path.exists():
                continue
            try:
                status = json.loads(path.read_text())
            except (OSError, ValueError) as error:
                errors.append({"path": str(path), "error": str(error)})
                continue
            for role in ("engine", "supervisor"):
                identity = status.get(role)
                if identity:
                    identities.append((identity["pid"], identity["created"], role))
        for pid, created, role in identities:
            try:
                process = psutil.Process(pid)
                if process.create_time() != created:
                    continue
                cpu = process.cpu_times()
                processes.append(
                    {
                        "pid": pid,
                        "created": created,
                        "role": role,
                        "rss_bytes": process.memory_info().rss,
                        "cpu_seconds": cpu.user + cpu.system,
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        samples.append(
            {
                "time": time.monotonic(),
                "pool": pool.snapshot(),
                "processes": processes,
                "errors": errors,
            }
        )
        try:
            await asyncio.wait_for(stop.wait(), interval)
        except asyncio.TimeoutError:
            pass


def resource_summary(samples):
    by_identity = {}
    for row in samples:
        for process in row["processes"]:
            key = (process["pid"], process["created"])
            by_identity.setdefault(key, []).append(process)
    return {
        "sample_count": len(samples),
        "peak_sampled_rss_bytes": max(
            (sum(p["rss_bytes"] for p in row["processes"]) for row in samples),
            default=None,
        ),
        "sampled_cpu_seconds": sum(
            max(p["cpu_seconds"] for p in rows) - min(p["cpu_seconds"] for p in rows)
            for rows in by_identity.values()
        ),
        "peak_queue": max(
            (
                sum(t["queued"] for t in row["pool"]["tenants"].values())
                for row in samples
            ),
            default=None,
        ),
        "accounting": "sampled owned engines/supervisors and gateway-controller; CPU deltas and RSS are observational, not quotas",
    }
