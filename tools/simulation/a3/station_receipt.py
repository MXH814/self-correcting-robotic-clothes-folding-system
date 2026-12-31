"""Offline workstation receipt. Start from the exact clean station checkout.
No gateway or desktop. Only the explicitly selected fields leave the run folders.
"""
import argparse
from itertools import groupby
import json
import re
import subprocess
from pathlib import Path

from a3.adapter.fold import STAGES
from . import compare_fold
from .verify_fold import digest, verify
from .verify_live import read_ledger
from .verify_rest import check, load


def stage_sequence(rows):
    """Collapse adjacent repeats only, preserving any return to an earlier stage."""
    return [stage for stage, _ in groupby(row["stage"] for row in rows)]


def check_trace(trace, case, task, joint):
    """Match the visible run to the first review and download, without inferring identity."""
    preview = trace["preview"]
    check(preview["prepared"] and preview["visible"] and preview["frame"] == "0"
          and preview["task"] == "preview" and preview["label"] == "640 × 480", "preview")
    clicks = [(key, at) for key, at in trace["clicks"] if key in
              ("START", "TERMINATE", "inspect", "saveVideo", "live")]
    sequence = ["START"] + (["TERMINATE"] if case == "C" else []) + ["inspect", "saveVideo", "live"]
    # Ignore extra visits to the live tab before starting, and repeated downloads.
    index = 0
    times = []
    for key, at in clicks:
        if key == sequence[index]:
            times.append(at)
            index += 1
            if index == len(sequence):
                break
    check(index == len(sequence) and times == sorted(times) and abs(times[0]-preview["at"]) <= 100,
          "review order")
    phases = trace["phases"]
    check(phases and all(p["task"] == task for p in phases), "phase task")
    if case != "C":
        stages = stage_sequence(p for p in phases if p["state"] == "RUNNING")
        check(stages == list(STAGES), "phase order")
    check(any(visible and times[0] <= at <= times[-3] for at, _, _, visible in trace["frames"]),
          "no visible task frame")
    if joint:
        check(0 <= times[0] < times[-1] <= 300000, "manual round expired")


def trial(folder, row, joint=False):
    case = row["case"]
    media = folder/"media"
    v = load(folder/"browser.json")
    task = row["task"]
    video = media/task/"replay.mp4"
    camera = v["camera"]
    source = camera["video"]
    check(v["last"]["source"] == "simulation" and v["last"]["task_scope"] == "whole_garment"
          and v["last"]["task_id"] == task == source["task"] == v["replay"]["task_id"]
          and camera["preview"] and camera["tasks"] == [task] and (media/"preview.jpg").is_file()
          and v["replay"]["read_only"] and v["display"]["summary"] == v["display"]["scores"]
          and source["frames"] == row["frames"] and source["motion"] == bool(row["moves"]),
          f"{case} camera or history")
    check(v["downloads"] and all(
        item and item["task"] == task and item["sha256"] == row["video_sha256"]
        and item["bytes"] == video.stat().st_size for item in v["downloads"]), f"{case} download")
    if case in ("A", "B", "C"):
        check_trace(v["trace"], case, task, joint)
        if not joint:
            review = v["reopened"]
            check(review["task"] == task and review["readOnly"]
                  and review["measurements"] == v["measurements"]
                  and review["events"] == v["replay"]["count"]
                  and review["quality"] == row["quality"]
                  and review["download"] == "Isaac-"+task+".mp4", "history lookup")
    ledger = read_ledger(folder)
    events = ledger["events"]
    actual = [e for e in events if e["task_id"] == task]
    rest = row["stops"][-1]
    proof = {k: rest.get(k) for k in ("ack_ms", "confirmed_ms", "samples", "span_ms", "max_gap_ms")}
    check((row["stop"] == "CONFIRMED") == (proof["confirmed_ms"] is not None), "unproved rest")
    ages = [s["age_at_entry_s"] for s in row["scores"]]
    result = ledger["view"]["result"]
    measured = row["metrics"]
    if measured:
        check(measured == v["last"]["fold_metrics"], "browser quality")
        check(load(folder/"quality.json")["quality"] == row["quality"], "quality rubric")
    verified = []
    if case == "B":
        obs = [o for o in row["cuff"]["observations"] if o["purpose"] == "VERIFY"]
        check(len({o["observation"] for o in obs}) == len(obs) == 3
              and all(o["local"] and o["held"] for o in obs), "same cuff check")
        verified = [dict(sim_s=o["sim_s"], gap_mm=1000*o["gap_m"]) for o in obs]
    reasons = [e["reason_code"] for e in actual if e["reason_code"]]
    if case == "C":
        check(not row["moves"] and "GRASP_SENSOR_UNAVAILABLE" in reasons and not measured
              and not source["motion"] and row["frames"] == 1, "missing signal")
    report = {k:row[k] for k in ("case","task","trial","state","stop","quality","recovery","frames","video_sha256")}
    report.update(utc_start=actual[0]["utc"], utc_end=actual[-1]["utc"],
                  source="Isaac Sim", operator_input="observed" if joint else "automated",
                  terminal_reason=result["terminal_reason"], help_requested=result["help_requested"],
                  commands=len(row["moves"]), physics_steps=sum(m["steps"] for m in row["moves"]),
                  retries=sum(m["operation"]=="RECOVERY" for m in row["moves"]),
                  stages=stage_sequence(row["moves"]),
                  rest=proof, metrics=measured, quality_reason=result["quality_reason"],
                  observations=verified, events=v["replay"]["count"],
                  dropped_sensor="GRASP_SENSOR_UNAVAILABLE" in reasons,
                  max_score_age_ms=max(ages)*1000 if ages else None,
                  controls=[i["action"] for i in v["intents"]],
                  archive_lookup="operator" if joint else "twice" if "reopened" in v else "once",
                  matched_download=True, preview_sha256=digest(media/"preview.jpg"))
    if measured:
        report.update(samples=len(load(folder/"quality-input.json")["samples"]),
                      measured_sha256=digest(folder/"quality-input.json"))
    if "transfer" in row:
        report["transfer"] = row["transfer"]
    if "gap" in row:
        report["gap"] = row["gap"]
    if case in ("A", "B", "pause"):
        check(row["quality"] == "PASS" and not result["help_requested"], case+" failed whole garment")
    else:
        check(row["quality"] == "NOT_ASSESSED", "unexpected quality")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("first","repeat","stress","gap","joint","out"):
        parser.add_argument("--"+key, required=key!="joint", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    commit = subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip()
    check(re.fullmatch("[0-9a-f]{40}", commit) and commit == args.revision, "current revision")
    check(not subprocess.check_output(["git","status","--porcelain"]), "dirty checkout")
    plans = [("first","fold-check"),("repeat","fold-check"),("stress","fold-stress"),("gap","fold-smoke")]
    if args.joint:
        plans.insert(0,("joint","fold-joint"))
    batches, tasks, trials = {}, set(), set()
    station, version, hashes = None, None, None
    for name, batch in plans:
        root = getattr(args,name)
        verified = verify(root,commit)
        launch = verified["launch"]
        check(launch["batch"] == batch and launch["camera_gap"] == (name == "gap")
              and launch["station"] in ("original", "static", "line"), "batch mode")
        station = station or launch["station"]
        check(station == launch["station"], "station mode")
        rows = []
        for row in verified["rows"]:
            check(row["task"] not in tasks and row["trial"] not in trials, "duplicate trial")
            tasks.add(row["task"])
            trials.add(row["trial"])
            hashes = hashes or row["source_sha256"]
            check(row["source_sha256"] == hashes, "mixed source bytes")
            folder = root/row["case"]
            edge = load(folder/"browser.json")["edge"]
            version = version or edge
            check(version == edge,"browser changed")
            rows.append(trial(folder, row, name=="joint"))
        batches[name] = dict(batch=batch, utc=launch["utc"], wall_s=launch["elapsed_s"],
                             rows=rows, launch_sha256=digest(root/"launch.json"))
    args.out.mkdir(parents=True,exist_ok=False)
    compare_fold.export(args.first, args.repeat, args.out/"repeatability")
    paired = load(args.out/"repeatability"/"comparison.json")
    deltas = {}
    for name in "AB":
        entry = paired[name]
        check(entry["verdict"] == "PASS" and len(entry["landmarks"]) == 8, "repeatability "+name)
        deltas[name] = [pt["delta"] for pt in entry["landmarks"]]
    record = dict(revision=commit, edge=version, station=station,
                  manual="observed; verify operator separately" if args.joint else "pending",
                  clock="UTC, monotonic wall intervals in ms and Isaac step time in seconds",
                  max_error_deltas_w0=deltas, batches=batches)
    with (args.out/"receipt.json").open("x",encoding="utf8") as handle:
        json.dump(record, handle, indent=2, allow_nan=False, ensure_ascii=False)
    print("verified", len(tasks), "distinct tasks", station, "operator", record["manual"])


if __name__ == "__main__":
    main()
