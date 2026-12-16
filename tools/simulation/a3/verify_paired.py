"""Rebuild the P4 handoff. No imputation, external review or task success labels."""
import argparse
import hashlib
import json
from pathlib import Path
from math import isfinite

from a3.adapter.rest import measured
from a3.core.detectors import identity
from a3.core.study import join, validate_plan
from .landmarks import landmarks, reference
from .pads import MATERIAL, MODEL, PICK
from .paired import check_sequence, RELEASES
from .verify_rest import check, load


# Absolute tolerance for finite recomputed measurements only. A list index
# does not change the field path. Recorded data and decisions stay exact.
ABS_TOL = 1e-12
REFERENCE_FIELDS = {("shoulder_m",), ("hem_m",), ("initial_m",), ("targets_m",)}
PAD_FRAMES = ("lifted", "hold")
PAD_FINISH = ("transfer_0", "clear_0", "transfer_1", "clear_1", "turn")
CHECK_FIELDS = {("rows", k) for k in ("lifted_max_z_m", "span_s", "max_gap_s")} | {
    ("rows", "cuffs_m", frame) for frame in PAD_FRAMES + PAD_FINISH + ("relifted",)
}


def matches(actual, expected, computed=(), path=()):
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(
            matches(v, expected[k], computed, path + (k,)) for k, v in actual.items())
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            matches(a, b, computed, path) for a, b in zip(actual, expected))
    if isinstance(actual, float):
        if not (isfinite(actual) and isfinite(expected)):
            return False
        if path in computed:
            return abs(actual - expected) <= ABS_TOL
    return actual == expected


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_quality(folder, trial, names):
    import numpy as np
    q = load(folder/"quality-input.json")
    frames = [e for e in trial["events"] if e.get("frame","").startswith("end_")]
    x = np.load(folder/"endpoint.npy", allow_pickle=False)
    check(x.shape == (25,9844,3) and np.isfinite(x).all(), "terminal mesh")
    ref = reference(np.load(folder/"settled.npy",allow_pickle=False))
    ref["patches"] = [list(p) for p in ref["patches"]]
    check(matches({k: q.get(k) for k in ref}, ref, REFERENCE_FIELDS), "landmark identity")
    check(q["physical_anomaly"] is trial["physical_anomaly"], "physical anomaly")
    actual = check_sequence(trial["events"], ref["required_stages"], trial["outcome"])
    check(actual == q["completed_stages"], "stages")
    check(len(q["samples"]) == len(frames) == 25, "terminal count")
    for j,(f,sample) in enumerate(zip(frames,q["samples"])):
        check(f["valid"] and f["frame"] == "end_%02d"%j and sample["sim_s"] == f["sim_s"], "camera")
        check(matches(sample["positions_m"], landmarks(x[j]), {()}), "material coordinates")
    times = [f["sim_s"] for f in frames]
    check(times[-1]-times[0] >= 2 and all(0 < b-a <= .1 for a,b in zip(times,times[1:])), "cadence")
    trace = load(folder/"passive.json")
    consecutive = 0
    for a,b in zip(trace,trace[1:]):
        speeds = measured(a,b,names)
        ok = all(abs(v) <= (.005 if k.endswith("_opening") else .01) for k,v in speeds.items())
        consecutive = consecutive+1 if ok else 0
    rest = trace[-1]["sim_s"] if consecutive >= 8 else None
    check(rest == q["rest_sim_s"] and (rest is None or rest <= times[0]), "passive rest")
    return dict(passive_rest_sim_s=rest, completed_stages=q["completed_stages"],
                samples=len(times), span_s=times[-1]-times[0], max_gap_s=max(b-a for a,b in zip(times,times[1:])))


def verify_pads(actions, *, completed=False):
    expected = {"close": [(0, "close")], "inject": [(0, "open")], "reclose": [(0, "close")],
                "release_0": [(0, "open")], "close_right": [(1, "close")], "release_1": [(1, "open")],
                "grasp_hem": [(0, "close"), (1, "close")], "release_hem": [(0, "open"), (1, "open")]}
    held = set()
    releases = iter(RELEASES)
    for action in actions:
        if action["action"] in RELEASES:
            check(action["action"] == next(releases, None), "pad release order")
        rows = action.get("pads", [])
        check([(r["side"], r["command"]) for r in rows] == expected.get(action["action"], []), "pad command")
        for row in rows:
            side = row["side"]
            closed = row["command"] == "close"
            check(row["constraint"] is closed and (side in held) != closed, "pad constraint")
            check(len(row["centre_m"]) == 3 and all(isfinite(v) for v in row["centre_m"]), "pad position")
            if closed:
                held.add(side)
            else:
                held.remove(side)
    check(not held, "unreleased pad")
    if completed:
        check(next(releases, None) is None, "missing pad release")


def verify(path):
    import numpy as np
    plan = load(path/"plan.json")
    blocks = validate_plan(plan)
    check(digest(path/"profile.json") == plan["profile_sha256"], "profile")
    profile = load(path/"profile.json")
    batch = load(path/"launch.json")["batch"]
    check(batch in ("paired", "paired-pad") and (path/"complete.json").exists(), "incomplete batch")
    if batch == "paired-pad":
        check(plan["grasp_model"] == profile["model"] == MODEL and profile["material"] == MATERIAL,
              "pad model")
        check(plan["pad_sha256"] == profile["pad_sha256"] and profile["pick_m"] == list(PICK), "pad binding")
    else:
        check("grasp_model" not in plan and "model" not in profile, "unexpected pad model")
    names = profile["joints"]
    check(plan["window"] == dict(samples=25, stride_physics_steps=5, rest_steps=8, max_wait_steps=240), "window")
    check(plan["detector_sha256"] == plan["controller_sha256"], "shared diagnostic script")
    files = sorted(path.glob("*/trial.json"),key=lambda p:load(p)["start_wall_s"])
    schedule = [(bid,m) for bid,b in blocks.items() for m in b["order"]]
    check([(load(p)["block_id"],load(p)["method"]) for p in files] == schedule, "order")
    runs, previous, checks = [], {}, []
    for file in files:
        r = load(file)
        folder = file.parent
        bid = r["block_id"]
        check(folder.name == r["trial_id"] and r["plan_sha256"] == identity(plan), "binding")
        check(digest(path/("seed-%d.npz"%r["seed"])) == r["snapshot_sha256"], "snapshot")
        check(max(r["initial_max_abs"].values()) <= 1e-6, "reset")
        check({"settled.npy", "endpoint.npy", "quality-input.json", "passive.json", "lifted.npy"}
              <= r["files"].keys(), "missing file digest")
        for name,value in r["files"].items():
            check(Path(name).name==name and digest(folder/name)==value, "file digest")
        raw = np.load(folder/"settled.npy", allow_pickle=False)
        check(raw.shape==(9844,3) and np.isfinite(raw).all(), "settled")
        pick = np.array(PICK if batch == "paired-pad" else [-.4600427,.6103945,.02])
        for target in (pick, pick*[-1,1,1]):
            check(np.linalg.norm(raw-target,axis=1).min() <= .04, "pick region")
        if bid in previous:
            check(np.array_equal(raw,previous[bid]), "unequal starting mesh")
        previous[bid] = raw
        actions = [e for e in r["events"] if "action" in e]
        frames = {e["frame"]:e for e in r["events"] if "frame" in e}
        injection = [e for e in actions if e["action"]=="inject"]
        check(bool(injection)==(r["condition"]=="left_release") and len(injection)<=1, "injection")
        before, hold = frames["before"],frames["hold"]
        check(before["valid"] and hold["valid"] and before["open_delta_rad"]>=.2, "not closed")
        check((hold["open_delta_rad"]<.2)==bool(injection), "finger readback")
        if r["help"]:
            check(not any(e["start"]>hold["at"] for e in actions) or r["attempts"]>0, "motion after help")
        if r["attempts"]:
            check(r["attempts"] == 1 and "preflight" in frames and "verify" in frames and
                  frames["preflight"]["open_delta_rad"] < .2, "single regrasp")
        report = verify_quality(folder,r,names)
        if batch == "paired-pad":
            completed = r["outcome"] == "COMPLETED"
            verify_pads(actions, completed=completed)
            required = PAD_FRAMES + PAD_FINISH if completed else PAD_FRAMES
            if "verify" in frames:
                required += ("relifted",)
            report["cuffs_m"] = {}
            for key in required:
                check(key+".npy" in r["files"], "missing pad mesh")
                mesh = np.load(folder/(key+".npy"), allow_pickle=False)
                check(mesh.shape == raw.shape and np.isfinite(mesh).all(), "invalid pad mesh")
                report["cuffs_m"][key] = landmarks(mesh)[6:]
        r["action_count"] = len(actions)
        r["completed_stages"] = report["completed_stages"]
        checks.append(dict(block_id=bid,trial_id=r["trial_id"], settled_sha256=r["files"]["settled.npy"],
                           before_rad=before["open_delta_rad"], hold_rad=hold["open_delta_rad"],
                           lifted_max_z_m=float(np.load(folder/"lifted.npy",allow_pickle=False)[:,2].max()),
                           **report))
        if injection:
            r["injection_receipt"] = identity([before,injection[0],hold])
        r["run_sha256"] = digest(file)
        for key in ("events","files"):
            del r[key]
        runs.append(r)
    join(plan,runs,[])
    return {"plan":plan,"runs":runs,"checks":dict(launch=load(path/"launch.json"),rows=checks)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--compare",type=Path)
    args = parser.parse_args()
    results = verify(args.path)
    if args.out:
        args.out.mkdir(parents=True,exist_ok=False)
    for key,data in results.items():
        name = "p4-"+key+".json"
        if args.out:
            (args.out/name).write_text(json.dumps(data,allow_nan=False,indent=2)+"\n",encoding="utf8")
        if args.compare:
            fields = CHECK_FIELDS if key == "checks" else ()
            check(matches(data, load(args.compare/name), fields), name)
    print("Verified",len(results["runs"]),"pilot runs. Independent review pending.")
