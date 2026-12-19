"""T16: compare matched whole-garment trials, independent of the single-run rubric."""
import argparse
import csv
from hashlib import sha256
import json
from math import dist
from pathlib import Path

from .fold_rubric import assess, compare_reference
from .landmarks import landmarks
from .verify_live import read_ledger
from .verify_rest import check, load

TOLERANCE_W0 = .01


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


def configuration(folder):
    """Exclude only run identities, process timing and transient GPU memory."""
    profile = load(folder/"profile.json")
    rig = load(folder.parent/"profile.json")
    launch = load(folder.parent/"launch.json")
    profile["caps"].pop("device_session")
    for k in ("trial_id", "pid", "prepared"):
        profile.pop(k)
    rig.pop("init_s")
    check(profile["commit"] == launch["commit"] and launch["batch"] == "fold-check"
          and profile["early_open"] == (folder.name == "B"), "case configuration")
    return dict(seed=profile["seed"], revision=profile["commit"], batch=launch["batch"],
                gpu_driver=launch["gpu"].rsplit(",", 1)[0], dt=profile["dt"], early_open=profile["early_open"],
                minimum_rest_steps=profile.get("minimum_rest_steps", 0),
                preflight_steps=profile.get("preflight_steps", 0), flat=profile["flat_sha256"],
                faces=profile["faces_sha256"], reference=fingerprint(profile["reference"]),
                source=fingerprint(profile["source_sha256"]), rig=fingerprint(rig), profile=fingerprint(profile))


def extract(folder):
    """Run only at the workstation. Export fixed landmark centres, never the full mesh."""
    import numpy as np
    device = load(folder/"device.json")
    profile = load(folder/"profile.json")
    data = load(folder/"quality-input.json")
    record = read_ledger(folder)
    view = record["view"]
    check(device["task"] == record["task"] == data["task_id"]
          and device["trial"] == profile["trial_id"] and view["stop"] == "CONFIRMED"
          and view["state"] == record["terminal"] == "COMPLETED"
          and device["stops"][-1]["order"]["stop_request_id"] == data["stop_request_id"],
          "incomplete or foreign trial")
    compare_reference(profile["reference"], data)
    check(view["result"]["quality"] == assess(data)["quality"], "ledger quality")
    for key in ("flat", "faces"):
        check(sha256((folder/(key+".npy")).read_bytes()).hexdigest() == profile[key+"_sha256"], "mesh")
    trace = device["trace"]
    moves = [r for r in trace if "dispatch" in r]
    targets = [r for r in trace if "target" in r]
    frames = [r for r in trace if "observation" in r]
    # Early devices stored these times on the wire and the coordinates in
    # local observation meshes. Bind by observation ID, never by row position.
    wire = load(folder/"transport.json")["trace"]
    messages = [r["message"]["observation"] for r in wire if r.get("message", {}).get("event") == "OBSERVATION"]
    observations = {m["observation_id"]: m for m in messages}
    check(len(observations) == len(messages), "duplicate observation")
    preflight = []
    for frame in frames:
        if frame["purpose"] != "PREFLIGHT":
            continue
        oid = frame["observation"]
        check(len(oid) == 32 and all(c in "0123456789abcdef" for c in oid), "invalid observation")
        stamp = observations[oid]["sim_time_s"]
        points = landmarks(np.load(folder/(oid+".npy"), allow_pickle=False))
        check(stamp == frame.get("sim_s", stamp) and points == frame.get("landmarks_m", points),
              "preflight data mismatch")
        preflight.append(dict(observation_id=oid, sim_s=stamp, landmarks_m=points))
    pinches = []
    for r in trace:
        if r.get("pad", {}).get("original_indices"):
            pad = r["pad"]
            check(len(r["command"]) == 32 and all(c in "0123456789abcdef" for c in r["command"]),
                  "invalid command")
            mesh = np.load(folder/(r["command"]+"-close.npy"), allow_pickle=False)
            check(mesh[pad["indices"]].tolist() == pad["positions_m"], "material mismatch")
            pinches.append(dict(sim_s=r["sim_s"], indices=pad["indices"], centre_m=pad["centre_m"],
                                landmarks_m=landmarks(mesh)))
    check(len(pinches) == 1+int(folder.name == "B"), "missing pinch")
    dx = pinches[-1]["centre_m"][0]-pinches[0]["centre_m"][0]
    # fold_motion.sequence uses the measured pad shift only after recovery.
    adjust = min(.014, max(0., dx))
    steps = [dict(stage=m["stage"], leg=m["leg"], ticks=sum(t["command"] == m["command"] for t in targets))
             for m in moves]
    return dict(case=folder.name, task=device["task"], trial=device["trial"], config=configuration(folder),
                input_sha256=fingerprint(data), state=view["state"], stop=view["stop"],
                eligible=view["evaluation_eligible"], result=view["result"],
                stop_steps=[len(s["rows"]) for s in device["stops"]], first_tick_s=targets[0]["sim_s"],
                start_landmarks_m=frames[0].get("landmarks_m"), pinches=pinches,
                passive_steps=[len(r["passive"]) for r in trace if "settling" in r],
                preflight=preflight,
                retry_shift_m=dx, compensation_m=adjust, steps=steps,
                target_sha256=fingerprint([r["target"] for r in targets]))


def compare(case, trials, inputs):
    a, b = trials
    check(a["case"] == b["case"] == case and a["task"] != b["task"] and a["trial"] != b["trial"],
          "not independent matched trials")
    config = a["config"]
    differences = sorted(k for k in config.keys() | b["config"].keys() if config.get(k) != b["config"].get(k))
    labels = ("state", "stop", "eligible", "result")
    changed = [k for k in labels if a[k] != b[k]]
    errors = []
    for meta, data in zip(trials, inputs):
        measured = assess(data)
        check(data["task_id"] == meta["task"] and fingerprint(data) == meta["input_sha256"]
              and measured["quality"] in ("PASS", "FAIL") and measured["quality"] == meta["result"]["quality"],
              "wrong measurement")
        errors.append([[dist(p, target)/measured["w0_m"] for p, target in zip(s["positions_m"], data["targets_m"])]
                       for s in data["samples"]])
    rows = []
    for i in range(8):
        first, repeat = [[r[i] for r in run] for run in errors]
        delta = abs(max(first) - max(repeat))
        rows.append(dict(case=case, landmark="L%02d" % (i+1), first_max=max(first), repeat_max=max(repeat),
                         delta=delta, first_end=first[-1], repeat_end=repeat[-1],
                         end_delta=abs(first[-1]-repeat[-1]), within=delta <= TOLERANCE_W0))
    verdict = ("NOT_COMPARABLE" if differences else "FAIL" if changed or
               not all(r["within"] for r in rows) else "PASS")
    return dict(case=case, trials=trials, configuration_changes=differences, label_changes=changed,
                tolerance_w0=TOLERANCE_W0, verdict=verdict, landmarks=rows)


def export(first, repeat, out):
    reports = {}
    for case in ("A", "B"):
        pair = [root/case for root in (first, repeat)]
        reports[case] = compare(case, [extract(p) for p in pair],
                                [load(p/"quality-input.json") for p in pair])
    out.mkdir()
    (out/"comparison.json").write_text(json.dumps(reports, allow_nan=False, indent=2)+"\n", encoding="utf8")
    with (out/"landmarks.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(reports["A"]["landmarks"][0]), lineterminator="\n")
        writer.writeheader()
        for case, report in reports.items():
            writer.writerows(report["landmarks"])
            print(case, report["verdict"], "max delta / W0", max(r["delta"] for r in report["landmarks"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first", "repeat", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    export(args.first, args.repeat, args.out)
