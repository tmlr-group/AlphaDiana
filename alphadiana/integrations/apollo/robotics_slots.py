"""Exclusive GPU/port slots for concurrent Apollo RoboDojo episodes.

Each running episode owns one slot: a host GPU index (exported to Apollo's
rd-sim launcher as ``ROBODOJO_GPU``) and a worker port nobody else uses. A slot
changes only where an episode runs, never what it runs: seeds, case, budgets
and recipe stay fixed.

Ownership is host-wide, not per process: every Diana run of one user on a host
(for example a method and its in-batch VLA-only control) takes the same flock
files under ``ledger_dir``, one per GPU seat and one per port, and reserves its
start times in one shared ledger. Starts on one GPU are ``stagger_s`` apart
and at most ``MAX_STARTING`` simulators start within ``HOST_STARTING_S`` on the
host, as ``rd-slots`` advises. Simulators of other users remain ``rd-slots``'
concern.

A slot is handed back only when its port is free and no process of its
simulator remains; otherwise it is quarantined and, if it never clears,
retired for the rest of the run.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import socket
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STAGGER_S = 180.0
HOST_STARTING_S = 240.0  # a simulator's start-up burst lasts about 4 minutes
MAX_STARTING = 2  # at most 2 simulators starting per host (rd-slots)
QUARANTINE_S = 300.0
_KEYS = {"gpus", "per_gpu", "worker_port_base", "stagger_s", "ledger_dir"}


@dataclass(frozen=True)
class Slot:
    index: int
    gpu: int
    worker_port: int
    seat: int  # position on its GPU; seats are shared host-wide

    def to_dict(self) -> dict:
        return {"index": self.index, "gpu": self.gpu, "worker_port": self.worker_port}


def default_ledger_dir() -> Path:
    return Path(tempfile.gettempdir()) / f"alphadiana-robodojo-slots-{os.getuid()}"


def parse_gpu_slots(value) -> tuple[tuple[Slot, ...], float]:
    """Validate ``gpu_slots`` and expand it into ordered slots (GPU-major)."""
    if not isinstance(value, dict) or not set(value) <= _KEYS:
        raise ValueError(f"gpu_slots must be a mapping with keys {sorted(_KEYS)}")
    missing = {"gpus", "per_gpu", "worker_port_base"} - set(value)
    if missing:
        raise ValueError(f"gpu_slots is missing {sorted(missing)}")
    gpus = value["gpus"]
    if (
        not isinstance(gpus, list)
        or not gpus
        or any(type(g) is not int or g < 0 for g in gpus)
        or len(set(gpus)) != len(gpus)
    ):
        raise ValueError("gpu_slots.gpus must list distinct host GPU indices")
    per_gpu = value["per_gpu"]
    if type(per_gpu) is not int or per_gpu < 1:
        raise ValueError("gpu_slots.per_gpu must be a positive integer")
    base = value["worker_port_base"]
    count = len(gpus) * per_gpu
    if type(base) is not int or not 1024 <= base or base + count - 1 > 65535:
        raise ValueError("gpu_slots.worker_port_base leaves no valid port range")
    stagger = value.get("stagger_s", DEFAULT_STAGGER_S)
    if type(stagger) not in (int, float) or not math.isfinite(stagger) or stagger < 0:
        raise ValueError("gpu_slots.stagger_s must be a finite nonnegative number")
    ledger = value.get("ledger_dir")
    if ledger is not None and (
        not isinstance(ledger, str) or not os.path.isabs(ledger)
    ):
        raise ValueError("gpu_slots.ledger_dir must be an absolute path")
    slots = tuple(
        Slot(index=i, gpu=gpus[i // per_gpu], worker_port=base + i, seat=i % per_gpu)
        for i in range(count)
    )
    return slots, float(stagger)


def port_free(port: int) -> bool:
    """True when nothing listens on the loopback port (TIME_WAIT is fine)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def marked_pids(entry: str) -> list[int]:
    """Readable processes whose environment contains exactly ``entry``."""
    wanted = entry.encode()
    found = []
    for path in Path("/proc").glob("[0-9]*/environ"):
        try:
            if wanted in path.read_bytes().split(b"\0"):
                found.append(int(path.parent.name))
        except (OSError, ValueError):
            continue
    return found


def rdsim_slot_hooks(environ):
    """Probe and reclaim a slot by its port and its rd-sim cache marker.

    Apollo's rd-sim launcher gives each simulator ``RD_CACHE=<cache_base>/
    gpu<G>-port<P>``; the host-side rd-sim process keeps it after the worker
    is gone, so it identifies a payload that outlived a killed episode.
    """
    cache_base = None
    path = environ.get("RDSIM_LAUNCH_CONFIG")
    if path:
        try:
            cache_base = json.loads(Path(path).read_text()).get("cache_base")
        except (OSError, ValueError, AttributeError):
            cache_base = None

    def marker(slot):
        return "RD_CACHE=" + os.path.join(
            cache_base, f"gpu{slot.gpu}-port{slot.worker_port}"
        )

    def probe(slot):
        if not port_free(slot.worker_port):
            return False
        return not cache_base or not marked_pids(marker(slot))

    def reclaim(slot):
        for pid in marked_pids(marker(slot)) if cache_base else ():
            try:
                os.kill(pid, 9)
            except OSError:
                pass

    return probe, reclaim


class SlotPool:
    """Host-wide slot ownership, start spacing and post-episode quarantine."""

    def __init__(
        self,
        slots,
        stagger_s,
        *,
        ledger_dir=None,
        probe=None,
        reclaim=None,
        clock=time.time,
        sleep=time.sleep,
        poll_s=2.0,
        host_starting_s=HOST_STARTING_S,
        max_starting=MAX_STARTING,
        quarantine_s=QUARANTINE_S,
    ):
        self._slots = tuple(slots)
        self._stagger = stagger_s
        self._ledger = Path(ledger_dir) if ledger_dir else default_ledger_dir()
        self._ledger.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._probe = probe or (lambda slot: port_free(slot.worker_port))
        self._reclaim = reclaim
        self._clock, self._sleep, self._poll = clock, sleep, poll_s
        self._window, self._max_starting = host_starting_s, max_starting
        self._quarantine = quarantine_s
        self._lock = threading.Lock()
        self._held: dict[int, list[int]] = {}
        self.retired: dict[int, str] = {}

    def __len__(self) -> int:
        return len(self._slots)

    @property
    def free_count(self) -> int:
        return len(self._slots) - len(self._held)

    def _try_lock(self, slot: Slot) -> list[int] | None:
        handles = []
        for name in (f"gpu{slot.gpu}-seat{slot.seat}", f"port{slot.worker_port}"):
            fd = os.open(self._ledger / f"{name}.lock", os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(fd)
                for held in handles:
                    os.close(held)
                return None
            handles.append(fd)
        return handles

    def _take(self) -> Slot | None:
        with self._lock:
            if len(self.retired) == len(self._slots):
                raise RuntimeError("Every GPU slot is quarantined; stop and inspect")
            for slot in self._slots:
                if slot.index in self._held:
                    continue
                handles = self._try_lock(slot)
                if handles is not None:
                    self._held[slot.index] = handles
                    return slot
        return None

    def _reserve_start(self, gpu: int) -> float:
        """Reserve the earliest start honouring GPU stagger and host start rate."""
        fd = os.open(self._ledger / "starts.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            path = self._ledger / "starts.json"
            try:
                ledger = json.loads(path.read_text())
            except (OSError, ValueError):
                ledger = {}
            now = self._clock()
            gpus = {str(k): float(v) for k, v in ledger.get("gpu", {}).items()}
            starts = [
                float(s) for s in ledger.get("host", []) if s > now - self._window
            ]
            start = max(now, gpus.get(str(gpu), -math.inf) + self._stagger)
            while True:
                near = [s for s in starts if abs(s - start) < self._window]
                if len(near) < self._max_starting:
                    break
                start = min(s + self._window for s in near)
            gpus[str(gpu)] = start
            starts.append(start)
            path.write_text(json.dumps({"gpu": gpus, "host": sorted(starts)}))
            return start
        finally:
            os.close(fd)

    def acquire(self) -> Slot:
        slot = self._take()
        while slot is None:
            self._sleep(self._poll)
            slot = self._take()
        start = self._reserve_start(slot.gpu)
        wait = start - self._clock()
        if wait > 0:
            self._sleep(wait)
        return slot

    def release(self, slot: Slot) -> bool:
        """Return the slot once it is clean; retire it if it never clears."""
        with self._lock:
            if slot.index not in self._held or slot.index in self.retired:
                raise ValueError("Slot released twice or not from this pool")
        waited, reclaimed = 0.0, False
        while not self._probe(slot):
            if waited >= self._quarantine:
                with self._lock:
                    # Keep its locks: no run on this host may reuse it now.
                    self.retired[slot.index] = "simulator or port still busy"
                return False
            if (
                not reclaimed
                and self._reclaim is not None
                and waited >= self._quarantine / 2
            ):
                self._reclaim(slot)
                reclaimed = True
            self._sleep(self._poll)
            waited += self._poll
        with self._lock:
            for fd in self._held.pop(slot.index):
                os.close(fd)
        return True
