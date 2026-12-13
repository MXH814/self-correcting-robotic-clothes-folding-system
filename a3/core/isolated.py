"""A single disposable scorer for the local service. No device or journal in the child.

One supervisor thread owns the private pipe and the child. The controller just posts
work and signals revocation. The scorer is application-supplied, never user-supplied.
"""
import multiprocessing as mp
import threading
import time

from .guards import fresh
from .worker import Computation, score, worker

# Only give up early when the one-second frame lease has already expired.
# Reserve 100 ms of the two-second limit for scheduling, shutdown and observation.
STOP_AFTER_S = 1.90


def _child(pipe, scoring_function):
    try:
        while True:
            phase, features, captured = pipe.recv()
            # Python 3.9 perf_counter origins can differ between Windows processes.
            # Use durations only. The parent's receipt of READY follows this stamp.
            # Adding the entire local round trip gives a conservative entry age.
            sent = time.perf_counter()
            pipe.send("READY")
            parent_receipt = pipe.recv()
            entered = parent_receipt + (time.perf_counter() - sent)
            raw = error = None
            if not fresh(captured, entered):
                error = "STALE_AT_INFERENCE"
            else:
                try:
                    raw = scoring_function(phase, features)
                except Exception:
                    error = "INFERENCE_FAILED"
            pipe.send((entered, raw, error))
    except (EOFError, OSError):
        return
    finally:
        pipe.close()


class IsolatedScorer:
    """Reuse the child for normal calls. Never reuse a cancelled or failed call's pipe."""
    def __init__(self):
        self._supervisor = worker()
        self._context = mp.get_context("spawn")
        self._process = self._pipe = self._active = self._detector = None

    def _reset(self):
        proc = self._process
        if proc is None:
            return True
        self._pipe.close()
        if proc.is_alive():
            proc.kill()
        proc.join(.05)
        if proc.exitcode is None:
            # Leave the old handle in place. Do not launch a concurrent scorer.
            return False
        proc.close()
        self._process = self._pipe = self._detector = None
        return True

    def _connect(self, detector):
        if self._detector is detector and self._process.is_alive():
            return
        if not self._reset():
            raise RuntimeError("WORKER_EXIT_UNCONFIRMED")
        local, remote = self._context.Pipe()
        proc = self._context.Process(target=_child, args=(remote, detector.score),
                                     name="folding-isolated-score", daemon=True)
        try:
            proc.start()
        except Exception:
            local.close()
            raise
        finally:
            remote.close()
        self._process, self._pipe, self._detector = proc, local, detector

    def _run(self, cancelled, submitted, detector, phase, features, captured, clock):
        try:
            if cancelled.is_set():
                return Computation(None, submitted, clock(), "REVOKED")
            self._connect(detector)
            self._pipe.send((phase, features, captured))
            ready = False
            while True:
                remaining = submitted + STOP_AFTER_S - clock()
                if cancelled.is_set() or remaining <= 0:
                    reason = "REVOKED" if cancelled.is_set() else "DECISION_TIMEOUT"
                    exited = self._reset()
                    now = clock()
                    return Computation(None, submitted, now, reason if exited else
                                       "WORKER_EXIT_UNCONFIRMED", now if exited else None)
                if self._pipe.poll(min(.005, remaining)):
                    message = self._pipe.recv()
                    if not ready:
                        if message != "READY":
                            raise RuntimeError("WORKER_PROTOCOL")
                        self._pipe.send(clock())
                        ready = True
                    else:
                        entered, raw, error = message
                        return Computation(raw, entered, clock(), error)
        except Exception:
            self._reset()
            return Computation(None, submitted, clock(), "INFERENCE_FAILED")

    def prewarm(self, detector):
        """Overlap process launch with boot checks. The control loop never waits on it."""
        return self._supervisor.submit(self._connect, detector)

    def submit(self, fn, detector, phase, features, captured, clock):
        if fn is not score:
            raise ValueError("SCORE_OPERATIONS_ONLY")
        signal = threading.Event()
        future = self._supervisor.submit(self._run, signal, clock(), detector, phase, features,
                                         captured, clock)
        self._active = (future, signal)
        return future

    def interrupt(self, future):
        if self._active and self._active[0] is future:
            self._active[1].set()

    def shutdown(self, **_):
        if self._active:
            self._active[1].set()
        closed = self._supervisor.submit(self._reset)
        self._supervisor.shutdown(wait=True)
        if not closed.result():
            raise RuntimeError("WORKER_EXIT_UNCONFIRMED")
