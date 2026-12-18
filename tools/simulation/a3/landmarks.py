"""Fixed TCLC_018 material correspondence, independent of the final samples."""
from math import dist

# Six neighbouring material indices per landmark, fixed before the 25-sample run.
# Order: shoulders, hem corners, collar centre, hem centre, cuffs.
PATCHES = ((2340,7065,7021,2076,1924,1986), (7113,3291,4334,3551,4335,3667),
           (9699,6803,6792,9622,9698,6806), (6875,9706,9637,6915,9739,6884),
           (6645,6646,9766,6512,6513,9767), (9743,9722,9669,6861,9667,9664),
           (4931,4983,4826,4827,4865,4932), (5762,5908,5838,5837,5910,5712))


def landmarks(x):
    return [x[list(ids)].mean(axis=0).tolist() for ids in PATCHES]


def reference(flat):
    return reference_from_initial(landmarks(flat))


def reference_from_initial(initial):
    # One horizontal fold. Keep shoulders/collar fixed, fold hem up to
    # the shoulder line. Sleeve endpoints use the controller's opposing targets.
    target = [p.copy() for p in initial]
    shoulder_y = (initial[0][1]+initial[1][1])/2
    for i in (2,3,5):
        target[i][1] = shoulder_y
        target[i][2] = .040
    target[6:] = [[.160156,1.0065818,.035],[-.160156,1.0065818,.035]]
    return dict(shoulder_m=dist(*initial[:2]), hem_m=dist(*initial[2:4]),
                targets_m=target, initial_m=initial, patches=[list(p) for p in PATCHES],
                required_stages=["left","right","hem"])
