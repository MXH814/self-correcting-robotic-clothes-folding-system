"""Offline handoff check. Requires this Git checkout, standard Python and no Isaac or browser."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4]))
from tools.simulation.a3.review_live import review

REV = "b6ec7f535e1a756b5c4182f9305a9be06dbc5c81"


def check(ok, label):
    if not ok:
        raise ValueError(label)


def data(name):
    return json.loads((HERE / name).read_bytes())


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def check_hashes(folder, sources):
    hashes = [sha256(f.read_bytes()).hexdigest() + "  " + f.relative_to(folder).as_posix()
              for f in sorted(sources, key=lambda f: f.relative_to(folder).as_posix())]
    check(hashes == (folder / "SHA256SUMS.txt").read_text("utf8").splitlines(), folder.name + " hashes")


def batch(name, views, seen):
    folder = HERE / name
    check_hashes(folder, [folder / "index.json", folder / "records.zip"])
    index = data(folder / "index.json")
    check(index["launch"]["batch"] == name and index["launch"]["commit"] == REV, name)
    review(folder / "records.zip", index, REV)
    cases, clips, motions, stops = [table(folder / (k + ".csv")) for k in ("cases", "media", "motions", "stops")]
    rows = index["rows"]
    check(len(motions) == sum(len(r["moves"]) for r in rows), "extra or missing motion")
    check(len(stops) == sum(len(r["stops"]) for r in rows), "extra or missing stop")
    evidence = [v for v in views if v["batch"] == name]
    for r, c, clip, v in zip(rows, cases, clips, evidence, strict=True):
        task, key = r["task"], r["case"]
        for value in (task, r["trial"], r["session"], *r["request_ids"]):
            check(value and value not in seen, key + " reused id")
            seen.add(value)
        check(all(t["case"] == key and t["task"] == task for t in (c, clip, v)), key + " identity")
        check(c["trial"] == r["trial"] and c["device_session"] == r["session"] and
              c["requests"].split() == r["request_ids"] and int(c["events"]) == r["replay_events"] and
              c["stop"] == r["stop"] and c["state"] == r["state"] and int(c["sent"]) == len(r["moves"]) and
              int(c["completed"]) == sum(m["completed"] for m in r["moves"]), key + " outcome")
        for m, exported in zip(r["moves"], [m for m in motions if m["task"] == task], strict=True):
            check(exported["command"] == m["command"] and exported["authorization"] == m["authorization_id"]
                  and exported["observation"] == m["observation_id"] and exported["decision"] == m["decision_id"]
                  and exported["complete"] == str(m["completed"]) and int(exported["steps"]) == m["steps"],
                  key + " motion")
        for stop, exported in zip(r["stops"], [s for s in stops if s["task"] == task], strict=True):
            check(exported["request"] == stop["request"] and exported["command"] == stop["command"]
                  and exported["device"] == r["session"] and exported["ack_seq"], key + " halt")
            for field in ("ack_ms", "samples", "span_ms", "max_gap_ms", "confirmed_ms"):
                check((float(exported[field]) if exported[field] else None) == stop.get(field), key + " " + field)
        check(v["display"]["summary"] == v["display"]["scores"] == c["t08"].split(" / ") and
              v["display"]["scores"][1] == "未评估" and v["read_only"], key + " T08")
        check(v["browser_sha256"] == r["files"]["browser.json"] and v["response"]["preview"] and
              v["response"]["tasks"] == [task] and v["response"]["video"]["task"] == task and
              v["response"]["video"]["frames"] == int(clip["frame_count"]) and
              v["response"]["video"]["motion"] == (int(clip["motion_frames"]) > 0), key + " camera")
        check(v["downloads"] == [dict(task=task, sha256=clip["mp4_sha256"], bytes=int(clip["mp4_size"]))]
              and clip["same_download_sha256"] == "True", key + " download")
        if key in ("A", "B", "pause"):
            check(v["live_labels"] == int(clip["live_labels"]) >= 3, key + " live labels")
        if name == "web-joint":
            actions = [x[0] for x in v["clicks_ms"] if x[0] in ("enter", "START", "TERMINATE", "inspect", "saveVideo", "live")]
            check(actions == ["enter", "START", "TERMINATE", "inspect", "saveVideo", "live"], key + " operator sequence")
    print(name, len(rows), "tasks,", len(stops), "stop requests,", sum(r["replay_events"] for r in rows), "events")
    return clips


def playback(clips):
    players = data("playback-validation.json")
    packages = data("media-packages.json")
    offline = data("offline-left.json")
    check(players["revision"] == offline["revision"] == packages["revision"] == REV, "media revision")
    left = packages["left"]["files"]
    check(len(left) == len(offline["rows"]) == 6 and not offline["issues"] and offline["context_offline"], "offline")
    for c, p in zip(clips, players["rows"], strict=True):
        check(c["task"] == p["task"] and c["mp4_sha256"] == p["video_sha256"] and p["match"]
              and p["controls"] == p["dropped"] == 0 and p["decoded"] == round(10 * p["duration_s"])
              and p["middle_s"] == p["duration_s"] / 2 and p["return_current"], "player")
        for kind in ("网页实录", "相机原片"):
            asset, = [f for f in left if f["task"] == c["task"] and f["kind"] == kind]
            item, = [i for i in offline["rows"] if i["file"] == asset["file"]]
            check(item["task"] == c["task"] and item["sha256"] == asset["sha256"] and
                  item["ended"] and item["fullscreen"] and not item["dropped"] and
                  item["switch_ms"] < 10000 and abs(item["seek_s"] - asset["duration_s"]/2) < .04, "local clip")
            if kind == "相机原片":
                check(asset["sha256"] == p["video_sha256"], "original bytes")
    whole = packages["whole"]
    measurements = data("../whole-1218/b6ec7f5/results.json")["batches"]["abc"]["records"]
    for r, item, movie in zip(measurements, whole["videos"], whole["playback"]["rows"], strict=True):
        check(r["task"] == item["task"] and r["video_sha256"] == item["sha256"]
              and movie["src"] == item["name"] and movie["ended"] and not movie["dropped"]
              and movie["total"] == r["camera_frames"] + 20, "whole garment clip")
    print("Playback and media metadata OK. Original MP4 files remain on the workstation.")


def main():
    check_hashes(HERE, [p for p in HERE.rglob("*") if p.is_file() and p != HERE / "SHA256SUMS.txt"
                        and "__pycache__" not in p.parts])
    checks = data("checks.json")
    display = data("display.json")
    check(checks["revision"] == display["revision"] == REV and len(checks["passed"]) == 11
          and checks["status"] == "automated checks passed" and len(display["rows"]) == 11, "revision or scope")
    seen = set()
    batch("web-check", display["rows"], seen)
    playback(batch("web-joint", display["rows"], seen))
    starts = data("restart.json")["rows"]
    check([r["mode"] for r in starts] == ["demo", "stream", "rebind"] and
          all(r["launch"]["commit"] == REV and r["safe"] and r["verified"] for r in starts)
          and starts[-1]["visible_live_labels"] >= 3 and not starts[-1]["replay_intents"], "restart")
    d, c = data("software.json")["rows"]
    check(d["return_events"][-1]["event"] == "VALIDATION_ACCEPTED" and d["result"]["manual"] and
          any(r["event"] == "VALIDATION_REJECTED" for r in d["return_events"]) and
          c["stop"] == "UNCONFIRMED" and not c["sent"] and
          all(r["history_matches"] and not r["read_only_actions"] for r in (c, d)), "software")
    print("Restart, software and SHA-256 OK")


if __name__ == "__main__":
    main()
