"""Bounded asynchronous scoring. All control and window mutation stay in Engine."""
import concurrent.futures as futures
from dataclasses import dataclass
from typing import Optional

from .guards import fresh


@dataclass(frozen=True)
class Computation:
    raw: Optional[float]
    started: float
    finished: float
    error: Optional[str] = None
    stopped_at: Optional[float] = None


def score(detector, phase, features, captured, clock):
    now = clock()
    if not fresh(captured, now):
        return Computation(None, now, now, "STALE_AT_INFERENCE")
    try:
        raw = detector.score(phase, features)
    except Exception:
        return Computation(None, now, clock(), "INFERENCE_FAILED")
    return Computation(raw, now, clock())


class Inline:
    """Deterministic test executor. Only used with synthetic inputs."""

    def submit(self, fn, *args):
        f = futures.Future()
        f.set_result(fn(*args))
        return f

    def shutdown(self, **_):
        pass


def worker():
    return futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="folding-score")
