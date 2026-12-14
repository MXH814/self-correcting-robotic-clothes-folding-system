"""Recalculate timing and aligned replay decisions. Standard library only."""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[3]
HISTORY = ROOT / "docs/research/zhangmingbo/pre-abc-evidence-20261109"
MA = ROOT / "docs/assignment-3/evidence/ma"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf8")


def timing(path):
    runs = []
    for r in read(path/"stop.json"):
        for key in ("dispatch", "halt", "returned"):
            if isinstance(r[key], dict):
                r[key] = r[key]["wall_s"]
        samples, current, first = r["samples"], [], None
        for s in samples:
            assert len(s["q_rad_s"]) == 60 and all(map(math.isfinite,s["q_rad_s"]))
            assert max(map(abs,s["q_rad_s"])) == s["max_abs_rad_s"]
            t = s["wall_s"]
            if current and not 0 < t-current[-1] <= .020000001:
                current = []
            if s["max_abs_rad_s"] > .01:
                current = []
                continue
            current.append(t)
            if first is None and len(current) >= 6 and t-current[0] >= .1 and t-r["halt"] <= 1:
                first = t-r["halt"]
        runs.append(dict(command=r.get("command_id", "local-"+str(len(runs))), mode=r["mode"], dispatch=r["dispatch"],
                         halt=r["halt"], return_delay_ms=round(1000*(r["returned"]-r["halt"]),3),
                         n=len(samples), first_rad_s=samples[0]["max_abs_rad_s"],
                         first_joint_only_s=first, max_gap_ms=round(1000*max(
                         b["wall_s"]-a["wall_s"] for a,b in zip(samples,samples[1:])),3),
                         confirmed=False, missing=["SDK_queue","gripper_opening_m_s"]))
    return dict(source="simulation", launch=read(path/"launch.json"), profile=read(path/"profile.json"),
                raw_sha256=sha(path/"stop.json"), runs=runs, median_ms={k:median(
                    r["return_delay_ms"] for r in runs if r["mode"]==k) for k in ("single","sync20")})


def visible(rgb_status, ffj1_rad):
    # No positive grasp sensor. A closed finger and a quiet RGB report do not prove contact.
    if rgb_status is None or ffj1_rad is None:
        return "UNKNOWN"
    if rgb_status == "ANOMALY" or ffj1_rad < .20:
        return "BLOCK"
    return "UNKNOWN"


def replay():
    path = HISTORY / "B"
    trace = read(path/"observation-trace.json")
    by_id = {o["observation_id"]:o for o in trace["observations"]}
    events = [json.loads(line) for line in (path/"pre-demo-events.jsonl").read_text().splitlines()]
    joint = trace["joint_names_runtime_order"]["left"].index("FFJ1")
    rgbs = {e["clock"]["sim_step"]:e for e in events if e["kind"]=="OFFICIAL_DETECTION"}
    windows = []
    for event in events:
        if event["kind"] != "CONTINUATION_HOLD_CHECK":
            continue
        step, geometry = event["clock"]["sim_step"], event["report"]
        rgb = rgbs[step]
        obs = by_id[rgb["observation"]["observation_id"]]
        assert obs["joint_read_end"]["sim_step"] == step
        assert str(obs["rendering_frame"]) == rgb["observation"]["frame_id"]
        assert geometry["trial_id"] == trace["trial_id"] == rgb["trial_id"]
        assert abs(geometry["observed_sim_s"]-rgb["observation"]["read_sim_time_s"]) < .00001
        q = obs["joint_state"]["left"]["position_rad"][joint]
        status = rgb["report"]["status"]
        windows.append(dict(step=step, observation_id=obs["observation_id"], frame=obs["rendering_frame"],
                            frame_index=obs["frame_index"], sim_s=obs["rendering_time_s"], ffj1_rad=q,
                            geometry_id=geometry["observation_id"], reference=geometry["status"],
                            rgb=status, visible=visible(status,q), missing=visible(None,q),
                            old_path=event["request"]["kind"]))
    conflict = read(MA/"p2-conflict.json")
    assert conflict["observation_id"] == windows[-1]["observation_id"]
    controls = []
    for event in events:
        if event["kind"] != "OFFICIAL_DETECTION":
            continue
        obs = by_id[event["observation"]["observation_id"]]
        if event["report"]["status"]=="ANOMALY" or event["observation"]["phase"]=="RELEASE":
            controls.append(dict(id=obs["observation_id"], phase=event["observation"]["phase"],
                                 status=event["report"]["status"], frame_index=obs["frame_index"]))
    return dict(source="replay",trial_id=trace["trial_id"],independent_trials=1,windows=windows,
                rgb_counts=dict(Counter(w["rgb"] for w in windows)),
                geometry_counts=dict(Counter(w["reference"] for w in windows)),
                visible_counts=dict(Counter(w["visible"] for w in windows)),
                help_if_held_required=sum(w["visible"]!="ALLOW" for w in windows),
                missing_counts=dict(Counter(w["missing"] for w in windows)),
                conflict_frame=windows[-1]["frame"], conflict_replay=conflict["results"],
                conflict_block=visible(conflict["results"][1]["status"],windows[-1]["ffj1_rad"]),
                controls=dict(Counter(c["phase"] for c in controls)), blind_review=None,
                wait_observed_s=None, wrong_allow_rate=None, wrong_block_rate=None,
                archive_sha256=trace["frame_archive"]["sha256"])


def inspect_trial(folder):
    trial = read(folder/"trial.json")
    observations = read(folder/"visible.json")
    geom = {g["id"]:g for g in read(folder/"geometry.json")}
    dispatch = read(folder/"dispatch.json")
    assert len(dispatch) == trial["dispatch_count"]
    windows = []
    for phase in dict.fromkeys(o["phase"] for o in observations):
        group = [o for o in observations if o["phase"]==phase]
        ref = [geom[o["id"]] for o in group]
        heights = [g["patch_m"][2] for g in ref]
        distances = [g["distance_m"] for g in ref]
        valid = len(group) >= 3 and group[-1]["sim_s"]-group[0]["sim_s"] >= .2 and all(
            0 < b["sim_s"]-a["sim_s"] <= .25 for a,b in zip(group,group[1:]))
        status = "UNKNOWN"
        if valid and min(heights)>=.15 and max(distances)<=.12:
            status = "HELD"
        if valid and (max(heights)<.15 or min(distances)>.12):
            status = "OUTSIDE"
        if phase in ("closed","legal_release"):
            status = "EXCLUDED"
        windows.append(dict(phase=phase, ids=[o["id"] for o in group], first_s=group[0]["sim_s"],
                       last_s=group[-1]["sim_s"], reference=status, min_height=min(heights),
                       max_distance=max(distances), valid_rgb=sum(o["rgb_valid"] for o in group),
                       last_open_delta=group[-1]["open_delta_rad"],
                       observable="EXCLUDED" if status=="EXCLUDED" else "BLOCK" if all(o["rgb_valid"] and o["model_ready"] and
                       o["open_delta_rad"]<.2 for o in group) else "UNKNOWN", missing="UNKNOWN"))
    return dict(**{k:v for k,v in trial.items() if k not in ("events","patch_ids")}, windows=windows,
                wall_duration_s=trial["end"]["wall_s"]-trial["start_wall_s"],
                reset_settle_s=trial["ready"]["wall_s"]-trial["start_wall_s"],
                sim_duration_s=trial["end"]["sim_s"]-trial["ready"]["sim_s"],
                after_check=len(dispatch)-trial["dispatch_count_at_check"] if "dispatch_count_at_check" in trial else None,
                hashes={f.name:sha(f) for f in folder.glob("*.json")})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cpu", type=Path)
    p.add_argument("--batch", type=Path)
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    save(args.out/"p3-replay.json", replay())
    if args.cpu:
        save(args.out/"cpu-stop.json", timing(args.cpu))
    if args.batch:
        batch = args.batch
        name = read(batch/"launch.json")["batch"]
        save(args.out/(name+"-stop.json"), timing(batch))
        trials = [inspect_trial(f.parent) for f in sorted(batch.glob("*/trial.json"))]
        save(args.out/(name+"-trials.json"), trials)
