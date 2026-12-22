"""Numeric telemetry for one Studio CLI process. Never emit provider payloads."""

import json
import os
from dataclasses import asdict, dataclass
from math import isfinite


def _resident_mib() -> int | None:
    if os.name != "nt":
        return None
    import ctypes

    # PROCESS_MEMORY_COUNTERS: two DWORDs followed by eight SIZE_T values.
    class Counters(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                    ("peak", ctypes.c_size_t), ("resident", ctypes.c_size_t),
                    ("other", ctypes.c_size_t * 6)]

    counters = Counters()
    size = ctypes.sizeof(counters)
    if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(counters), size):
        return round(counters.resident / 2**20)
    return None


@dataclass
class GenerationMetrics:
    requests: int = 0
    tokens: int | None = None
    cost: float | None = None
    priced: int = 0
    cache: int = 0
    hits: int = 0
    repairs: int = 0
    alternativesAccepted: int = 0
    audioReduced: bool = False
    blocked: int = 0
    syntheses: int = 0
    pairs: int = 0

    def usage(self, tokens: int | None, cost: object) -> None:
        if tokens is not None:
            self.tokens = (self.tokens or 0) + tokens
        if isinstance(cost, (int, float)) and isfinite(cost) and cost >= 0:
            self.cost = (self.cost or 0) + cost
            self.priced += 1

    def publish(self, **counts: int) -> None:
        try:
            values = dict(asdict(self), ram=_resident_mib(), **counts)
            print("studio_metrics=" + json.dumps(values, allow_nan=False), flush=True)
        except (OSError, ValueError, AttributeError):
            # A missing counter must never turn a committed item into a failed job.
            return


# Studio launches a fresh interpreter for each command, including audio-only repairs.
metrics = GenerationMetrics() if os.environ.get("MULTILANG_STUDIO_PROGRESS") == "1" else None
