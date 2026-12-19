"""Material correspondence for the known, initially flat TCLC_018 left cuff."""
from math import dist, isfinite

# In the *flat* table frame, allow two neighbouring pinches (2 x the
# 10 mm pad + 17 mm overlap). Never search a folded surface for the cuff.
COUNT = 12
NEIGHBOUR_M = .054
CUFF_RADIUS_M = .065
MIN_LIFT_M = .12
MAX_SEPARATION_M = .08


def indices(ids):
    return (isinstance(ids, (list, tuple)) and len(ids) == COUNT
            and all(type(i) is int and 0 <= i < 9844 for i in ids) and len(set(ids)) == COUNT)


def point(p):
    return (isinstance(p, (list, tuple)) and len(p) == 3
            and all(type(n) in (int, float) and isfinite(n) for n in p))


def region(rows):
    return isinstance(rows, list) and len(rows) == COUNT and all(map(point, rows))


def centre(rows):
    return [sum(axis)/COUNT for axis in zip(*rows)]


def same_cuff(original, picked, landmark):
    """All candidates must border the frozen target and stay near L07."""
    return (region(original) and region(picked) and point(landmark)
            and all(dist(p, landmark) <= CUFF_RADIUS_M for p in original + picked)
            and all(min(dist(p, q) for q in original) <= NEIGHBOUR_M for p in picked))


def track(original, picked, pad, *, raised):
    """Require the old *and* new patch to follow the pad; unrelated folds cannot vote."""
    if not (region(original) and region(picked) and point(pad)):
        raise ValueError("MISSING_MATERIAL_POINTS")
    gap = max(min(dist(p, pad) for p in patch) for patch in (original, picked))

    def follows(patch):
        mid = centre(patch)
        return (dist(mid, pad) <= MAX_SEPARATION_M and (not raised or mid[2] >= MIN_LIFT_M)
                and sum(dist(p, pad) <= MAX_SEPARATION_M and (not raised or p[2] >= MIN_LIFT_M)
                        for p in patch) > COUNT//2)

    return gap, follows(original) and follows(picked)
