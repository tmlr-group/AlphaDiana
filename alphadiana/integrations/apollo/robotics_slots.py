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
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STAGGER_S = 180.0
HOST_STARTING_S = 240.0  # a simulator's start-up burst lasts about 4 minutes
MAX_STARTING = 2  # at most 2 simulators starting per host (rd-slots)
QUARANTINE_S = 300.0
_KEYS = {
    "gpus",
    "per_gpu",
    "worker_port_base",
    "stagger_s",
    "ledger_dir",
    "host_max_starting",
    "host_starting_s",
}
LEDGER_VERSION = 2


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
    slot_policy(value)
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


def slot_policy(value: dict) -> dict:
    """Start spacing of a ``gpu_slots`` setting, recorded with every run."""
    stagger = value.get("stagger_s", DEFAULT_STAGGER_S)
    starting = value.get("host_max_starting", MAX_STARTING)
    window = value.get("host_starting_s", HOST_STARTING_S)
    if type(starting) is not int or starting < 1:
        raise ValueError("gpu_slots.host_max_starting must be a positive integer")
    if type(window) not in (int, float) or not math.isfinite(window) or window < 0:
        raise ValueError(
            "gpu_slots.host_starting_s must be a finite nonnegative number"
        )
    return {
        "stagger_s": float(stagger),
        "host_max_starting": starting,
        "host_starting_s": float(window),
    }


def _process_start(pid: int) -> int | None:
    """A host-local process birth time, paired with its PID in the ledger."""
    if sys.platform == "darwin":
        import psutil

        try:
            return round(psutil.Process(pid).create_time() * 1_000_000)
        except psutil.Error:
            return None
    try:
        data = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    # Fields after the parenthesised command; starttime is field 22 overall.
    return int(data[data.rindex(")") + 2 :].split()[19])


def owner_alive(pid: int, start: int | None) -> bool:
    return start is not None and _process_start(pid) == start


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


class SlotsCancelled(RuntimeError):
    """The run is terminating; the episode never started."""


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
        sleep=None,
        poll_s=2.0,
        host_starting_s=HOST_STARTING_S,
        max_starting=MAX_STARTING,
        quarantine_s=QUARANTINE_S,
        owner=None,
        alive=owner_alive,
    ):
        self._slots = tuple(slots)
        self._stagger = stagger_s
        self._ledger = Path(ledger_dir) if ledger_dir else default_ledger_dir()
        self._ledger.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._probe = probe or (lambda slot: port_free(slot.worker_port))
        self._reclaim = reclaim
        self._cancelled = threading.Event()
        # Cancellable by default, so a terminating run never sleeps on.
        self._sleep = sleep or self._cancelled.wait
        # Quarantine keeps waiting for a clean slot even while terminating.
        self._settle = sleep or time.sleep
        self._clock, self._poll = clock, poll_s
        self._owner = owner or (os.getpid(), _process_start(os.getpid()))
        self._alive = alive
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

    def _ledger_update(self, change):
        """Read, change and write the host start ledger under its lock.

        Each reservation names its owner (PID and kernel start tick). Future
        reservations whose owner is gone are phantoms and are dropped; past
        ones of a dead owner still count until they age out, because the
        simulator they started may outlive it.
        """
        fd = os.open(self._ledger / "starts.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            path = self._ledger / "starts.json"
            try:
                ledger = json.loads(path.read_text())
            except (OSError, ValueError):
                ledger = {}
            entries = (
                ledger.get("reservations", [])
                if ledger.get("version") == LEDGER_VERSION
                else []
            )
            now = self._clock()
            horizon = now - max(self._window, self._stagger)
            entries = [
                e
                for e in entries
                if e["t"] > horizon
                and (e["t"] <= now or self._alive(e["pid"], e["pstart"]))
            ]
            result = change(entries, now)
            path.write_text(
                json.dumps({"version": LEDGER_VERSION, "reservations": entries})
            )
            return result
        finally:
            os.close(fd)

    def _reserve_start(self, gpu: int) -> float:
        """Reserve the earliest start honouring GPU stagger and host start rate."""

        def reserve(entries, now):
            last = max((e["t"] for e in entries if e["gpu"] == gpu), default=None)
            start = now if last is None else max(now, last + self._stagger)
            while True:
                near = [e["t"] for e in entries if abs(e["t"] - start) < self._window]
                if len(near) < self._max_starting:
                    break
                start = min(t + self._window for t in near)
            pid, pstart = self._owner
            entries.append({"t": start, "gpu": gpu, "pid": pid, "pstart": pstart})
            return start

        return self._ledger_update(reserve)

    def _cancel_start(self, gpu: int, start: float) -> None:
        pid, pstart = self._owner

        def cancel(entries, now):
            entries[:] = [
                e
                for e in entries
                if not (
                    e["gpu"] == gpu
                    and e["t"] == start
                    and (e["pid"], e["pstart"]) == (pid, pstart)
                )
            ]

        self._ledger_update(cancel)

    def cancel(self) -> None:
        """Stop handing out slots; waiting acquires give up."""
        self._cancelled.set()

    def _wait(self, seconds: float) -> None:
        self._sleep(seconds)
        if self._cancelled.is_set():
            raise SlotsCancelled("The run is terminating; no new episode starts")

    def acquire(self) -> Slot:
        if self._cancelled.is_set():
            raise SlotsCancelled("The run is terminating; no new episode starts")
        slot = self._take()
        while slot is None:
            self._wait(self._poll)
            slot = self._take()
        try:
            start = self._reserve_start(slot.gpu)
        except BaseException:
            self._drop(slot)
            raise
        wait = start - self._clock()
        try:
            if wait > 0:
                self._wait(wait)
            elif self._cancelled.is_set():
                raise SlotsCancelled("The run is terminating; no new episode starts")
        except BaseException:
            # Never leave a future reservation or a held slot behind.
            self._cancel_start(slot.gpu, start)
            self._drop(slot)
            raise
        return slot

    def _drop(self, slot: Slot) -> None:
        with self._lock:
            for fd in self._held.pop(slot.index, ()):
                os.close(fd)

    def release(self, slot: Slot) -> bool:
        """Return the slot once it is clean; retire it if it never clears."""
        with self._lock:
            if slot.index not in self._held or slot.index in self.retired:
                raise ValueError("Slot released twice or not from this pool")
        waited, reclaimed = 0.0, False
        # A terminating run must exit within its bound: reclaim at once and,
        # if the slot is still busy, retire it (its flocks end with the run).
        limit = 0.0 if self._cancelled.is_set() else self._quarantine
        while not self._probe(slot):
            if limit == 0.0 and not reclaimed and self._reclaim is not None:
                self._reclaim(slot)
                reclaimed = True
                self._settle(min(self._poll, 1.0))
                continue
            if waited >= limit:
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
            self._settle(self._poll)
            waited += self._poll
        self._drop(slot)
        return True
