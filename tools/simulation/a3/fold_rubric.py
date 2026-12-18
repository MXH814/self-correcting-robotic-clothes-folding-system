"""L01–L08 table-frame measurements. Stdlib only, also usable under -I -S."""
from itertools import combinations
from math import dist, isclose, isfinite

from .landmarks import PATCHES, reference_from_initial

STAGES = ["left", "right", "hem"]
SAMPLE_COUNT = 25
STRIDE = 5
LIMITS = dict(mean=.08, peak=.16, sleeve=.08, step=.01, span=.02)
FIELDS = ("targets_m", "initial_m", "patches", "shoulder_m", "hem_m", "required_stages")


def finite(n):
    return type(n) in (float, int) and isfinite(n)


def points(rows):
    return (isinstance(rows, list) and len(rows) == len(PATCHES)
            and all(isinstance(p, list) and len(p) == 3 and all(map(finite, p)) for p in rows))


def validate_reference(ref):
    """The endpoint cannot supply the list of fields or redefine the target."""
    if not isinstance(ref, dict):
        raise ValueError("REFERENCE_MISSING")
    for field in FIELDS:
        if field not in ref:
            raise ValueError("REFERENCE_MISSING_" + field.upper())
    for field in ("initial_m", "targets_m"):
        if not points(ref[field]):
            raise ValueError("REFERENCE_INVALID_" + field.upper())
    groups = ref["patches"]
    if (not isinstance(groups, list) or len(groups) != len(PATCHES)
            or not all(isinstance(g, list) and all(type(i) is int for i in g)
                       and tuple(g) == expected for g, expected in zip(groups, PATCHES))):
        raise ValueError("REFERENCE_INVALID_PATCHES")
    expected = reference_from_initial(ref["initial_m"])
    for key in ("shoulder_m", "hem_m"):
        width = ref[key]
        if not (finite(width) and width > 0 and isclose(width, expected[key], abs_tol=1e-12, rel_tol=0)):
            raise ValueError("REFERENCE_INVALID_" + key.upper())
    if not .30 <= (ref["shoulder_m"] + ref["hem_m"]) / 2 <= .40:
        raise ValueError("REFERENCE_INVALID_WIDTH")
    if ref["required_stages"] != expected["required_stages"]:
        raise ValueError("REFERENCE_INVALID_STAGES")
    if ref["targets_m"] != expected["targets_m"]:
        raise ValueError("REFERENCE_INVALID_TARGETS_M")


def compare_reference(frozen, data):
    validate_reference(frozen)
    validate_reference(data)
    for k in FIELDS:
        if frozen[k] != data[k]:
            raise ValueError("REFERENCE_CHANGED_" + k.upper())


def _score(data):
    """Validated input only. Same limits and boundary convention as the frozen pilot."""
    width = (data["shoulder_m"] + data["hem_m"]) / 2
    samples = [r["positions_m"] for r in data["samples"]]
    errors = [[dist(a, b) / width for a, b in zip(row, data["targets_m"])] for row in samples]
    worst = dict(mean=max(sum(row) / len(PATCHES) for row in errors),
                 peak=max(map(max, errors)),
                 sleeve=max(max(row[6:]) for row in errors),
                 step=max(dist(a, b) / width for track in zip(*samples)
                          for a, b in zip(track, track[1:])),
                 span=max(dist(a, b) / width for track in zip(*samples)
                          for a, b in combinations(track, 2)))
    if not all(map(finite, worst.values())):
        raise ValueError("NONFINITE_MEASUREMENT")
    reasons = [k for k, value in worst.items() if value > LIMITS[k] + 1e-12]
    if data["physical_anomaly"]:
        reasons.append("physics")
    return dict(quality="FAIL" if reasons else "PASS", reasons=reasons, w0_m=width, worst=worst)


def assess(data):
    """Score a complete 25-frame window. No grade for missing or malformed evidence."""
    try:
        validate_reference(data)
        samples = data.get("samples")
        if (data.get("completed_stages") != STAGES or not isinstance(samples, list)
                or len(samples) != SAMPLE_COUNT):
            raise ValueError("INCOMPLETE_WINDOW")
        if (not finite(data["rest_sim_s"]) or type(data["physical_anomaly"]) is not bool
                or not all(finite(data[k]) and data[k] >= 0 for k in ("hem_skew_mm", "thickness_mm"))):
            raise ValueError("INVALID_WINDOW")
        for i, row in enumerate(samples):
            if (not points(row["positions_m"]) or not finite(row["sim_s"])
                    or not isclose(row["sim_s"] - data["rest_sim_s"], (1+i*STRIDE)/60,
                                   abs_tol=1e-6, rel_tol=0)):
                raise ValueError("INVALID_SAMPLE")
        return _score(data)
    except ValueError as exc:
        return dict(quality="NOT_ASSESSED", reason=str(exc))
    except (KeyError, TypeError, OverflowError):
        return dict(quality="NOT_ASSESSED", reason="INVALID_WINDOW")
