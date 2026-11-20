"""Exclusive GPU/port slots for concurrent Apollo RoboDojo episodes.

Each running episode owns one slot: a host GPU index (exported to Apollo's
rd-sim launcher as ``ROBODOJO_GPU``) and a worker port nobody else uses. Slots
are filled GPU by GPU, and starts on the same GPU are spaced by ``stagger_s``
so simulator start-up never overlaps on one card. A slot changes only where an
episode runs, never what it runs: seeds, case, budgets and recipe stay fixed.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass

DEFAULT_STAGGER_S = 180.0
_KEYS = {"gpus", "per_gpu", "worker_port_base", "stagger_s"}


@dataclass(frozen=True)
class Slot:
    index: int
    gpu: int
    worker_port: int

    def to_dict(self) -> dict:
        return {"index": self.index, "gpu": self.gpu, "worker_port": self.worker_port}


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
    slots = tuple(
        Slot(index=i, gpu=gpus[i // per_gpu], worker_port=base + i)
        for i in range(count)
    )
    return slots, float(stagger)


class SlotPool:
    """Hand out free slots, lowest index first, spacing starts per GPU."""

    def __init__(self, slots, stagger_s, *, clock=time.monotonic, sleep=time.sleep):
        self._slots = tuple(slots)
        self._stagger = stagger_s
        self._clock, self._sleep = clock, sleep
        self._free = set(range(len(self._slots)))
        self._condition = threading.Condition()
        self._next_start: dict[int, float] = {}

    def __len__(self) -> int:
        return len(self._slots)

    def acquire(self) -> Slot:
        with self._condition:
            while not self._free:
                self._condition.wait()
            slot = self._slots[min(self._free)]
            self._free.discard(slot.index)
            # Reserve this start time while holding the lock, so two episodes
            # on one GPU can never compute the same start.
            now = self._clock()
            start = max(now, self._next_start.get(slot.gpu, now))
            self._next_start[slot.gpu] = start + self._stagger
        if start > now:
            self._sleep(start - now)
        return slot

    def release(self, slot: Slot) -> None:
        with self._condition:
            if slot.index in self._free or self._slots[slot.index] != slot:
                raise ValueError("Slot released twice or not from this pool")
            self._free.add(slot.index)
            self._condition.notify()
