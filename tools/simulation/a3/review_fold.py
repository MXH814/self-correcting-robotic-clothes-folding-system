"""Check shareable motion and cuff evidence with stdlib only, no scene files."""
from math import dist, isclose

from . import cuff
from .verify_rest import check


def counts(row):
    commands, steps, retries = (row[k] for k in ("commands", "steps", "recovery_commands"))
    check(all(type(n) is int and n >= 0 for n in (commands, steps, retries))
          and retries <= commands <= steps <= 60*commands, "invalid motion counts")
    if row["state"] == "COMPLETED" or row["local_recovery"] == "HELD":
        check(commands > retries and steps > 0, "completion without motion")
    if row["local_recovery"] == "HELD":
        check(retries == 1, "held without retry")


def correspondence(data, moves):
    first, retry = data["pinches"]
    a, b = first["indices"], retry["indices"]
    check(cuff.indices(a) and cuff.indices(b)
          and cuff.same_cuff(first["flat_m"], retry["flat_m"], data["landmark_m"]), "foreign material")
    for field in ("flat_m", "positions_m"):
        check(cuff.region(first[field]) and cuff.region(retry[field]), "missing positions")
    flat = dict(zip(a, first["flat_m"]))
    check(all(flat.get(i, p) == p for i, p in zip(b, retry["flat_m"])), "material moved in flat frame")
    for pinch in (first, retry):
        check(cuff.point(pinch["pad_m"]) and min(dist(p, pinch["pad_m"]) for p in pinch["positions_m"]) < .04,
              "empty pinch")
    drop = data["before_slip"]
    check(drop["original_indices"] == a and dist(drop["before_slip"], cuff.centre(drop["original_positions_m"])) < 1e-10
          and cuff.track(drop["original_positions_m"], drop["original_positions_m"], drop["pad_m"],
                         raised=True)[1], "not raised before slip")
    motion = [m for m in moves if m["stage"] == "LEFT"]
    i, = [i for i, m in enumerate(motion) if m["operation"] == "RECOVERY"]
    check(i >= 2 and i+1 < len(motion)
          and [(m["command"], m["leg"]) for m in motion[i-2:i+1]] ==
          [(first["command"], "grasp"), (drop["command"], "lift"), (retry["command"], "retry")]
          and motion[i]["observation_id"] == data["preflight"] and motion[i+1]["leg"] == "transfer",
          "wrong regrasp command")
    frames = data["observations"]
    ids = [f["observation"] for f in frames]
    check(len(ids) == len(set(ids)) and all(x["sim_s"] < y["sim_s"] for x, y in zip(frames, frames[1:])),
          "duplicate or unordered observation")
    pre = ids.index(data["preflight"])
    end = ids.index(data["verified"])
    check(0 < pre < end < ids.index(motion[i+1]["observation_id"])
          and first["sim_s"] < drop["sim_s"] < frames[0]["sim_s"] <= frames[pre]["sim_s"]
          < retry["sim_s"] < data["finish_sim_s"] < frames[pre+1]["sim_s"], "recovery order")
    verify = frames[pre+1:end+1]
    check(frames[0]["purpose"] == "MONITOR" and frames[pre]["purpose"] == "PREFLIGHT"
          and len(verify) >= 3 and all(r["purpose"] == "VERIFY" for r in verify)
          and all(isclose(y["sim_s"]-x["sim_s"], .1, abs_tol=1e-6) for x, y in zip(verify, verify[1:])),
          "unverified recovery")
    for k, frame in enumerate(frames):
        original, actual = frame["original_positions_m"], frame["positions_m"]
        check(frame["side"] == 0 and frame["original_indices"] == a and frame["indices"] == (a if k <= pre else b)
              and frame["local"] is True, "substituted target")
        by_id = dict(zip(a, original))
        check(all(by_id.get(i, p) == p for i, p in zip(frame["indices"], actual)), "conflicting material positions")
        gap, follows = cuff.track(original, actual, frame["pad_m"], raised=True)
        score = max(0., 1.-gap/.05) if frame["delta_rad"] >= .20 else 0.
        check(dist(frame["original_m"], cuff.centre(original)) < 1e-10
              and dist(frame["patch_m"], cuff.centre(actual)) < 1e-10
              and isclose(gap, frame["gap_m"], abs_tol=1e-10) and isclose(score, frame["score"], abs_tol=1e-10)
              and frame["held"] is (k > pre) and follows == (k > pre) and (score >= .20) == (k > pre),
              "cuff did not follow")


def check_motion(row):
    counts(row)
    moves = row["moves"]
    check(len(moves) == row["commands"] == len({m["command"] for m in moves})
          and row["steps"] == sum(m["steps"] for m in moves)
          and row["recovery_commands"] == sum(m["operation"] == "RECOVERY" for m in moves)
          and all(type(m["steps"]) is int and 0 < m["steps"] <= 60 and m["task"] == row["task"]
                  and m["operation"] in ("NORMAL", "RECOVERY") for m in moves), "inconsistent action summary")
    if row["state"] == "COMPLETED":
        check([m["stage"] for m in moves if m["leg"] == "release"] == ["LEFT", "RIGHT", "FINISH"]
              and moves[-1]["leg"] == "clear" and moves[-1]["command"] == row["rest"][-1]["last"],
              "completion not tied to full motion and final stop")
    if row["case"] == "B":
        check(row["local_recovery"] == "HELD" and row["state"] == "COMPLETED", "missing recovery")
        correspondence(row["cuff"], moves)
    else:
        check(not row.get("cuff") and row["local_recovery"] != "HELD", "unexpected recovery")
