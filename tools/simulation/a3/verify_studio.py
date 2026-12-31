"""Rebuild sanitized Z05/Z08 receipts from an offline Studio run, without starting Isaac."""
import argparse
import json
from pathlib import Path
import re

from .conveyor import BATCH_SIZE, DISTANCE, END, SOURCE, STRIDE
from .fold_quality import SAMPLE_COUNT
from .studio import DOCK_SPAN_M, matches_load, read_batch
from .verify_fold import digest, verify_execution
from .verify_live import SOURCES, read_ledger, revision_sources
from .verify_rest import check, load
from .whole_scene import EXTRA_FILES


def stroke(rows, motion):
    return dict(first_step=rows[0]["step"], last_step=rows[-1]["step"],
                start_sim_s=rows[0]["sim_s"], end_sim_s=rows[-1]["sim_s"],
                max_slip_mm=round(1000*motion["max_slip_m"], 6),
                last_12_span_mm=round(1000*motion["last_12_span_m"], 6))


def check_archive(folder, task, piece, metrics):
    archive = load(folder/"item.json")
    row, record = archive["row"], archive["record"]
    v = record["view"]
    check(record["read_only"] and row["task_id"] == v["task_id"] == task and row["piece"] == piece
          and row["quality"] == v["result"]["quality"] == "PASS" and v["fold_metrics"] == metrics
          and row["outcome"] == v["state"] == "COMPLETED" and row["transfer"] == v["transfer"] == "DELIVERED",
          "archived task or measurement mismatch")


def receipt(folder, profile, item):
    ledger = read_ledger(folder)
    task, events, view = ledger["task"], ledger["events"], ledger["view"]
    device = load(folder/"device.json")
    check(re.fullmatch("[a-f0-9]{32}", task) and re.fullmatch("[a-f0-9]{32}", profile["trial_id"])
          and view["source"] == "simulation" and view["task_scope"] == "whole_garment"
          and view["stop"] == "CONFIRMED" and not view["pending_stop"], "task identity or rest")
    proof, frames, final = verify_execution(folder, profile, ledger, device, batch_item=item)
    rest = device["stops"][-1]
    last = rest["rows"][-1]
    confirmed = next(e for e in reversed(events) if e["event"] == "REST_CONFIRMED")
    evidence = confirmed["details"]["evidence"]
    stop = rest["order"]["stop_request_id"]
    check(evidence["task_id"] == task and evidence["stop_request_id"] == stop
          and evidence["device_sim_s"] == last["sim_s"], "last confirmed stop")
    arrival = load(folder/"infeed.json")
    transfer = proof["transfer"]
    inbound = stroke(arrival["rows"], transfer["infeed"])
    check(inbound["end_sim_s"] < last["sim_s"], "arrival after final stop")
    result = view["result"]
    clip = f"media/{task}/replay.mp4"
    row = dict(case=folder.name, piece=profile.get("piece"), task_id=task, trial_id=profile["trial_id"],
               first_event_utc=events[0]["utc"], last_event_utc=events[-1]["utc"],
               mesh=arrival["mesh"], infeed=inbound, first_grasp=None,
               motion_commands=len(proof["moves"]), retries=view["attempts"], recovery=result["local_recovery"],
               final_stop=dict(stop_request_id=stop, confirmed_utc=confirmed["utc"], step=last["step"],
                               sim_s=last["sim_s"], verified_samples=len(evidence["samples"])),
               state=view["state"], reason=result["terminal_reason"], quality=result["quality"],
               measurement=None, outfeed=None, delivered=False, video=clip,
               infeed_images=len(list((folder/"media/infeed").glob("????.jpg"))),
               task_images=len(frames), replay_source_images=proof["frames"])
    refs = ["infeed.json", "flat.npy", "device.json"]
    if folder.name == "C":
        check(view["state"] == ledger["terminal"] == "TERMINATED" and result["help_requested"]
              and result["terminal_reason"] == "USER_TERMINATED" and result["quality"] == "NOT_ASSESSED"
              and view["help_reason"] == "GRASP_SENSOR_UNAVAILABLE" and not proof["moves"]
              and not any("target" in t or "pad" in t for t in device["trace"])
              and not any((folder/name).exists() for name in ("sampling.json", "quality-input.json", "endpoint.npy"))
              and not any(e["event"] in ("ORDER_SENT", "EVALUATION") for e in events), "C moved or graded")
        row["help_reason"] = view["help_reason"]
    else:
        check(result["quality"] == "PASS" and final and "outfeed" in transfer, "missing PASS or receipt")
        trace = device["trace"]
        first = next(t for t in trace if "target" in t)
        grasp = next(t for t in trace if t.get("pad", {}).get("command") == "close")
        check(grasp["pad"]["constraint"] and grasp["pad"]["side"] == 0
              and inbound["end_sim_s"] < first["sim_s"] <= grasp["sim_s"] < last["sim_s"],
              "motion before arrival or invalid first grasp")
        row["first_grasp"] = dict(first_motion_sim_s=first["sim_s"], sim_s=grasp["sim_s"],
                                  step=round(grasp["sim_s"]*60), command=grasp["command"])
        if proof["cuff"]:
            row["recovery_verified_observation"] = proof["cuff"]["verified"]
        row["measurement"] = dict(count=SAMPLE_COUNT, last_sim_s=final.last_sim_s, **proof["metrics"])
        row["outfeed"] = stroke(load(folder/"outfeed.json")["rows"], transfer["outfeed"])
        row["delivered"] = True
        refs += [grasp["command"]+"-close.npy", "sampling.json", "quality-input.json", "endpoint.npy",
                 "quality.json", "release.json", "outfeed.json", "released"]
        if item:
            check_archive(folder, task, item["piece"], proof["metrics"])
            check(profile["fast_line"] and not profile["fast_outfeed"] and profile["steady_outfeed"]
                  and profile["first_step"] < inbound["first_step"]
                  and 0 <= profile["dock_span_m"] == transfer["infeed"]["last_12_span_m"] <= DOCK_SPAN_M,
                  "docking evidence")
            if item["piece"] > 1:
                # 24 wake-up ticks followed by the 6 preview ticks before infeed.
                check(inbound["first_step"] == profile["first_step"] + 30, "unexpected wake-up interval")
            row["handoff"] = dict(previous_outfeed_step=profile["previous_step"], first_step=profile["first_step"])
    row["sha256"] = {key: digest(folder/key) for key in refs}
    row["sha256"][clip] = proof["video_sha256"]
    return row


def verify_handoff(previous, folder, prior, row):
    """Both sides must describe one exposure and two adjacent physical trays."""
    shared = load(folder/"handoff.json")
    outgoing = load(previous/"outfeed.json")
    check(shared["prior_trial"] == prior["trial_id"] and shared["prior_task"] == prior["task_id"]
          and shared["mesh"] != prior["mesh"] and shared["piece"] == prior["piece"]+1,
          "mixed handoff")
    for incoming, sent in zip(shared["rows"], outgoing["rows"], strict=True):
        check(incoming["step"] == sent["step"] and incoming["sim_s"] == sent["sim_s"]
              and incoming.get("frame") == sent.get("frame")
              and abs(incoming["carrier_m"][0]-sent["carrier_m"][0]-DISTANCE) < 1e-6,
              "unsynchronized carriers")
    for n, sent in enumerate(outgoing["rows"][::STRIDE]):
        frame = previous/"media"/prior["task_id"]/f'{sent["frame"]:08d}-outfeed.jpg'
        check(digest(frame) == digest(folder/f"media/handoff/{n:04d}.jpg"), "different handoff exposure")
    row["handoff"].update(prior_task=prior["task_id"], shared_steps=len(shared["rows"]),
                          shared_images=END//STRIDE+1, start_step=shared["rows"][0]["step"])
    row["sha256"]["handoff.json"] = digest(folder/"handoff.json")


def verify(root):
    """Accept a complete A/C/B series or a complete ten-piece delivery only."""
    batch = (root/"batch.json").is_file()
    setup = load(root/"profile.json")
    check(setup["source"] == "simulation" and setup["station"] == "line" and setup["physics_dt_s"] == 1/60
          and load(root/"complete.json")["elapsed_before_close_s"] > 0, "incomplete Studio run")
    folders = [p for d in root.iterdir() if d.is_dir() for p in d.iterdir() if p.is_dir()]
    check(len(folders) == (BATCH_SIZE if batch else 3), "unexpected item count")
    runs = [(p, load(p/"profile.json")) for p in folders]
    runs.sort(key=lambda pair: pair[1]["prepared"])
    first = runs[0][1]
    check([p.name for p, _ in runs] == (["line"]*BATCH_SIZE if batch else list("ACB")), "run order")
    check(re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", root.name)
          and re.fullmatch("[a-f0-9]{40}", first["commit"]), "run or revision id")
    inventory = SOURCES + EXTRA_FILES + (SOURCE,)
    if batch:
        inventory += ("tools/simulation/a3/batch_line.py",)
    expected = revision_sources(first["commit"], inventory)
    sources = first["source_sha256"]
    check(set(sources) == set(expected) and all(sources[k] in expected[k] for k in inventory)
          and setup["script_sha256"] == sources["tools/simulation/a3/workstation.py"]
          and setup["pad_sha256"] == sources["tools/simulation/a3/pads.py"], "source revision")
    rows = []
    report = dict(schema=1, run=root.name, commit=first["commit"], physics_hz=60,
                  feed="batch" if batch else "single", rows=rows)
    if batch:
        items, loaded, fingerprint = read_batch((root/"batch.json").read_bytes(), first["pid"])
        report.update(batch_sha256=fingerprint, loaded_step=loaded)
    previous = None
    for number, (folder, profile) in enumerate(runs, 1):
        check(profile["station"] == "line" and profile["dt"] == 1/60
              and all(profile[k] == first[k] for k in ("commit", "pid", "source_sha256")), "mixed runs")
        if batch:
            check(matches_load(profile, number, items, loaded, fingerprint, previous), "batch handoff")
        row = receipt(folder, profile, items[number-1] if batch else None)
        check(profile.get("coupled") == first.get("coupled"), "mixed conveyor modes")
        if first.get("coupled"):
            check(batch and profile.get("dock_only") is (number > 1)
                  and items[number-1]["fabric"] == "pumpkin", "unexpected line configuration")
            if number > 1:
                verify_handoff(runs[number-2][0], folder, rows[-1], row)
        check(not rows or rows[-1]["last_event_utc"] < row["first_event_utc"], "overlapping tasks")
        rows.append(row)
        if batch:
            previous = row["outfeed"]["last_step"]
    for key in ("task_id", "trial_id"):
        check(len({r[key] for r in rows}) == len(rows), "reused "+key)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--out", type=Path, help="create a new sanitized index")
    option.add_argument("--check", type=Path, help="compare against a published index")
    args = parser.parse_args()
    report = verify(args.root)
    if args.check:
        check(load(args.check) == report, "index mismatch")
    else:
        with args.out.open("x", encoding="utf8", newline="\n") as stream:
            json.dump(report, stream, allow_nan=False, indent=2)
            stream.write("\n")
    print(report["run"], report["commit"], len(report["rows"]), "verified")
