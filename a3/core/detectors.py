"""Detection port. The model sees only a phase and an observation vector.

One worker computes one score. Window state belongs to the single writer, so
a cancelled worker cannot mutate the next task's decision history.
"""
import hashlib
import json
import math
from collections import deque
from dataclasses import dataclass
from functools import partial
from typing import Callable, Optional, Tuple


def number(value):
    if type(value) is int:
        return value.bit_length() <= 1023
    return type(value) is float and math.isfinite(value)


def identity(data):
    encoded = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass(frozen=True)
class Detector:
    method: str
    calibration: str
    context: str
    encoder: str
    dimensions: int
    thresholds: Tuple[Tuple[str, float], ...]
    window: int
    max_gap_s: float
    score: Callable[[str, tuple], float]
    direction: str = "above"
    synthetic_only: bool = False

    def __post_init__(self):
        names = [k for k, _ in self.thresholds]
        if not all(isinstance(k, str) and k for k in
                   [self.method, self.context, self.encoder, self.calibration] + names):
            raise ValueError("MODEL_IDENTITY")
        if (self.direction not in ("above", "below") or not callable(self.score)
                or type(self.window) is not int or self.window < 1
                or type(self.dimensions) is not int or self.dimensions < 1
                or not number(self.max_gap_s) or self.max_gap_s <= 0
                or not names or len(set(names)) != len(names)
                or any(not number(v) or v < 0 for _, v in self.thresholds)):
            raise ValueError("INVALID_DETECTOR")

    def metadata(self):
        return dict(method=self.method, calibration=self.calibration, context=self.context,
                    encoder=self.encoder, dimensions=self.dimensions, window=self.window,
                    phase_thresholds=dict(self.thresholds), max_gap_s=self.max_gap_s,
                    direction=self.direction, synthetic_only=self.synthetic_only)

    def features(self, observation):
        if (observation.get("encoder_reference") != self.encoder
                or observation.get("context_reference") != self.context):
            raise ValueError("INPUT_CONTEXT_MISMATCH")
        values = observation.get("embedding")
        if (not isinstance(values, (tuple, list)) or len(values) != self.dimensions
                or not all(number(x) for x in values)):
            raise ValueError("INVALID_EMBEDDING")
        return tuple(values)


class Registry:
    """Explicit registrations in the composition root, never imported from a request."""

    def __init__(self, *detectors):
        self._methods = {}
        for detector in detectors:
            if detector.method in self._methods:
                raise ValueError("DUPLICATE_METHOD")
            self._methods[detector.method] = detector

    def select(self, method, *, calibration, context, encoder, source):
        if method not in self._methods:
            raise ValueError("UNREGISTERED_METHOD")
        d = self._methods[method]
        if (d.calibration, d.context, d.encoder) != (calibration, context, encoder):
            raise ValueError("INCOMPATIBLE_METHOD")
        if source not in ("synthetic", "simulation", "replay") or (
                d.synthetic_only and source != "synthetic"):
            raise ValueError("INCOMPATIBLE_SOURCE")
        return d


@dataclass(frozen=True)
class Finding:
    status: str
    reason: str
    raw_score: Optional[float] = None
    score: Optional[float] = None
    threshold: Optional[float] = None


class Monitor:
    def __init__(self, detector):
        self.detector = detector
        self._threshold = dict(detector.thresholds)
        self._window = deque(maxlen=detector.window)
        self.reset()

    def reset(self):
        self._window.clear()
        self._last = None

    def observe_score(self, task, generation, phase, frame_id, sim_time_s, raw):
        if phase not in self._threshold:
            self.reset()
            return Finding("UNKNOWN", "UNSUPPORTED_PHASE")
        if not number(raw) or raw < 0 or not number(sim_time_s) or sim_time_s < 0:
            self.reset()
            return Finding("UNKNOWN", "INVALID_SCORE_OR_CLOCK")
        key = task, generation, phase
        if self._last:
            previous, frame, t = self._last
            if key != previous:
                self.reset()
            elif frame == frame_id or sim_time_s <= t:
                self.reset()
                return Finding("UNKNOWN", "DUPLICATE_OR_REORDERED_FRAME")
            elif sim_time_s - t > self.detector.max_gap_s:
                self.reset()
        self._last = key, frame_id, sim_time_s
        self._window.append(raw)
        limit = self._threshold[phase]
        if len(self._window) < self.detector.window:
            return Finding("UNKNOWN", "WINDOW_WARMUP", raw, threshold=limit)
        score = sum(float(x) for x in self._window) / len(self._window)
        if not number(score):
            self.reset()
            return Finding("UNKNOWN", "INVALID_SCORE_OR_CLOCK")
        alert = score > limit if self.detector.direction == "above" else score < limit
        if alert:
            return Finding("ANOMALY", "OBSERVATION_OOD", raw, score, limit)
        return Finding("NORMAL", "WITHIN_NORMAL_REFERENCE", raw, score, limit)


def rnd_detector(model, meta):
    """Reuse the frozen, hash-checked A2 RND-OE network. CPU by default."""
    from research_tools.observation_detector import model_scores

    def score(phase, values):
        return model_scores(model, [{"embedding": values}])[0]

    return Detector(meta["method"], meta["package_id"], meta["context_reference"],
                    meta["encoder_reference"], meta["input_dim"],
                    tuple(sorted(meta["phase_thresholds"].items())),
                    meta["window"], meta["max_gap_s"], score)


def _rms(centers, phase, values):
    return math.dist(values, centers[phase]) / math.sqrt(512)


def distance_detector(centers, thresholds, *, context, encoder, window, max_gap_s):
    """RMS distance to the training centroid for the current hold phase."""
    frozen = {k: tuple(v) for k, v in centers.items()}
    if (not frozen or set(frozen) != set(thresholds)
            or any(len(row) != 512 or not all(number(x) for x in row) for row in frozen.values())):
        raise ValueError("INVALID_CENTROIDS")

    method = "phase-centroid-rms/1"
    calibration = identity([method, frozen, thresholds, context, encoder, window, max_gap_s])
    return Detector(method, calibration, context, encoder, 512,
                    tuple(sorted(thresholds.items())), window, max_gap_s, partial(_rms, frozen))


def _scalar(phase, values):
    return abs(values[0])


def fixture_detector():
    return Detector("fixture-distance/1", "fixture-only", "fixture", "scalar/1", 1,
                    (("LEFT_SLEEVE_HOLD", 0.5), ("RIGHT_SLEEVE_HOLD", 0.5)),
                    1, 0.25, _scalar, synthetic_only=True)
