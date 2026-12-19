"""Recheck the four f7de19c deliveries from a Git clone. No Isaac, browser or private data."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4]))
from tools.simulation.a3.fold_quality import measurements
from tools.simulation.a3.fold_rubric import assess, compare_reference
from tools.simulation.a3.review_fold import check_motion
from tools.simulation.a3.review_live import review
from tools.simulation.a3.verify_live import SOURCES, revision_sources
from tools.simulation.a3.verify_rest import check

REV = "f7de19c67d396910878e83020e3e807102acbd3a"
LABEL = {"PASS": "合格", "FAIL": "不合格", "NOT_ASSESSED": "未评估"}


def read(path):
    return json.loads((HERE / path).read_bytes())


def table(path):
    with (HERE / path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def digest(path):
    return sha256((HERE / path).read_bytes()).hexdigest()


def hashes():
    paths = sorted(f.relative_to(HERE).as_posix() for f in HERE.rglob("*")
                   if f.is_file() and "__pycache__" not in f.parts and f != HERE / "SHA256SUMS.txt")
    check([digest(p) + "  " + p for p in paths] == (HERE / "SHA256SUMS.txt").read_text("utf8").splitlines(),
          "file inventory or digest changed")


def operator(v, clip):
    check(v["driver"] == "observer" and v["controls"] == ["START", "TERMINATE"], "operator controls")
    taps = v["clicks_ms"]
    check([e[0] for e in taps] == ["enter", "START", "TERMINATE", "inspect", "saveVideo", "live"]
          and taps[-1][1] == int(clip["document_ms"]) < 300000, "clicks")
    details = dict(v["details_ms"])
    check(all(taps[2][1] < details[k] < taps[3][1] for k in ("outcomeDetails", "technical"))
          and all(taps[3][1] < details[k] < taps[-1][1] for k in ("reviewDetails", "eventDetails")), "details")
    duration = round(float(clip["mp4_duration_s"]) * 1000)
    events = v["player_ms"]
    check(any(e == "seeked" and .3 * duration < pos < .7 * duration for e, _, pos in events), "seek")
    start = next(t for e, t, _ in events if e == "full")
    end = next(t for e, t, _ in events if e == "exit")
    check(taps[3][1] < start < end < taps[-1][1] and
          any(e == "playing" and start < t < end and pos < 50 for e, t, pos in events) and
          any(e == "ended" and start < t < end and pos == duration for e, t, pos in events), "fullscreen")


def sleeve(batch, views):
    folder = HERE / batch
    index = read(folder / "index.json")
    check(index["launch"]["batch"] == batch, "batch")
    review(folder / "records.zip", index, REV)
    rows = index["rows"]
    cases, media, stops, motions = [table(folder / (k + ".csv")) for k in ("cases", "media", "stops", "motions")]
    shown = [v for v in views if v["batch"] == batch]
    with ZipFile(folder / "records.zip") as archive:
        for r, c, m, v in zip(rows, cases, media, shown, strict=True):
            key, task = r["case"], r["task"]
            b = json.loads(archive.read(key + "/browser.json"))
            check(all(t["case"] == key and t["task"] == task for t in (c, m, v)), "case identity")
            check(c["requests"].split() == r["request_ids"] and c["device_session"] == r["session"]
                  and c["trial"] == r["trial"] and int(c["events"]) == r["replay_events"]
                  and (c["state"], c["stop"]) == (r["state"], r["stop"])
                  and int(c["sent"]) == len(r["moves"])
                  and int(c["completed"]) == sum(x["completed"] for x in r["moves"]), "task summary")
            check(v["browser_sha256"] == r["files"]["browser.json"] and v["read_only"] and
                  v["controls"] == [i["action"] for i in b["intents"]] and
                  v["display"]["scores"] == v["display"]["summary"] == c["t08"].split(" / ")
                  and v["display"]["scores"][1] == "未评估", "result vs replay")
            video = v["response"]["video"]
            check(v["response"]["preview"] and v["response"]["tasks"] == [task] and
                  video == dict(task=task, frames=int(m["frame_count"]), motion=bool(r["moves"])) and
                  v["downloads"] == [dict(task=task, bytes=int(m["mp4_size"]), sha256=m["mp4_sha256"])]
                  and v["live_labels"] == int(m["live_labels"]), "camera or download")
            if key in ("A", "B", "pause"):
                check(v["live_labels"] >= 3, "inactive camera")
            if batch == "web-joint":
                operator(v, m)
    for (r, s), entry in zip(((r, s) for r in rows for s in r["stops"]), stops, strict=True):
        check(entry["task"] == r["task"] and entry["request"] == s["request"] and
              entry["command"] == s["command"] and entry["ack_seq"] and
              all((float(entry[k]) if entry[k] else None) == s.get(k)
                  for k in ("ack_ms", "samples", "span_ms", "max_gap_ms", "confirmed_ms")), "stop summary")
    for move, entry in zip((m for r in rows for m in r["moves"]), motions, strict=True):
        check(entry["command"] == move["command"] and entry["authorization"] == move["authorization_id"]
              and entry["observation"] == move["observation_id"] and int(entry["steps"]) == move["steps"]
              and entry["complete"] == str(move["completed"]), "motion summary")
    print(batch, len(rows), "tasks", len(stops), "stops", sum(r["replay_events"] for r in rows), "events")
    return rows


def recovery(folder, row):
    cuff, seq = row["cuff"], row["sequence"]
    check(cuff["landmark_m"] == row["baseline"]["initial_m"][6], "wrong L07")
    check(all(x["sequence"] < y["sequence"] for x, y in zip(seq, seq[1:])), "ledger order")
    obs = {e["observation_id"]: e for e in seq if e["event"] == "OBSERVATION"}
    sent = {e["command_id"]: e for e in seq if e["event"] == "ORDER_SENT"}
    retry, = [i for i, m in enumerate(row["moves"]) if m["operation"] == "RECOVERY"]
    move, transfer = row["moves"][retry:retry+2]
    done, = [e for e in seq if e["event"] == "SEGMENT_FINISHED" and e["command_id"] == move["command"]]
    verified, = [e for e in seq if e["event"] == "RECOVERY_VERIFIED"]
    check(verified["observation_id"] == cuff["verified"] and verified["status"] == "HELD"
          and obs[cuff["preflight"]]["sequence"] < sent[move["command"]]["sequence"] < done["sequence"]
          < obs[cuff["verified"]]["sequence"] < verified["sequence"]
          < obs[transfer["observation_id"]]["sequence"] < sent[transfer["command"]]["sequence"],
          "retry must finish and be verified before transport")
    for m in row["moves"]:
        order = sent[m["command"]]
        check(all(order[k] == m[k] for k in ("decision_id", "observation_id", "authorization_id", "operation")),
              "order identity")
    for f, c in zip(cuff["observations"], table(folder / "B-cuff.csv"), strict=True):
        check(c["task"] == row["task"] and c["observation"] == f["observation"]
              and c["purpose"] == f["purpose"] and float(c["sim_s"]) == f["sim_s"] == obs[f["observation"]]["sim_time_s"]
              and float(c["first_z_mm"]) == round(1000*f["original_m"][2], 3)
              and float(c["picked_z_mm"]) == round(1000*f["patch_m"][2], 3)
              and float(c["gap_mm"]) == round(1000*f["gap_m"], 3)
              and int(c["shared"]) == len(set(f["indices"]) & set(f["original_indices"]))
              and c["verified"] == str(f["observation"] == cuff["verified"])
              and c["held"] == str(f["held"]) and float(c["score"]) == round(f["score"], 6), "cuff table")


def garment(folder, batch, sources):
    report = read(folder / "results.json")
    check(report["launch"]["batch"] == batch and report["launch"]["commit"] == REV
          and report["source_sha256"] == sources, "different execution")
    rows = report["records"]
    expected = (["A", "C", "B"] if batch == "fold-check"
                else ["interrupt", "timeout", "disconnect", "pause", "deadline"])
    check([r["case"] for r in rows] == expected, "missing case")
    for r in rows:
        check_motion(r)
        k, grade = r["case"], r["quality"]
        check(r["read_only"] and r["display"]["summary"] == r["display"]["scores"] and
              r["display"]["scores"][1] == LABEL[grade] and r["autonomous_success"] is not True, "display")
        check(r["stop"] == ("UNCONFIRMED" if k == "timeout" else "CONFIRMED"), "stop")
        for i, s in enumerate(r["rest"]):
            if k == "timeout" and i == len(r["rest"])-1:
                check("samples" not in s and "confirmed_ms" not in s and r["reason"] == "REST_TIMEOUT", "timeout")
            else:
                check(6 <= s["samples"] <= 512 and s["span_ms"] >= 100 and 0 < s["max_gap_ms"] <= 20
                      and 0 <= s["ack_ms"] <= s["confirmed_ms"] <= 1000, "stop window")
        if k in ("C", "timeout"):
            check(not r["moves"] and r["camera_frames"] == 1 and r["help_requested"], "unexpected movement")
        if k == "deadline":
            check(len(r["worker_exits_s"]) == 3 and max(r["worker_exits_s"]) <= 2, "deadline")
        if k == "disconnect":
            check(r["reason"] == "ADAPTER_DISCONNECTED" and len(r["moves"]) == 1
                  and r["moves"][0]["steps"] == 30, "unexpected dispatch after disconnect")
        if k == "interrupt":
            check(r["rest"][-1]["interrupted"] == r["moves"][-1]["command"], "interrupted movement")
        if k not in ("A", "B", "pause"):
            check(r["state"] == ("FAILED" if k in ("timeout", "disconnect") else "TERMINATED")
                  and grade == "NOT_ASSESSED" and r["metrics"] is None and "landmarks" not in r, "incomplete grade")
            continue
        f = folder / (k + ".json")
        data = read(f)
        check(r["landmarks"] == f.name and digest(f) == r["landmarks_sha256"] == r["evaluation"]["evidence_ref"]
              and r["state"] == "COMPLETED" and data["task_id"] == r["task"]
              and data["stop_request_id"] == r["rest"][-1]["request"], "task, stop or evidence mismatch")
        compare_reference(r["baseline"], data)
        result = assess(data)
        events = [dict(event="OBSERVATION", details=d) for d in r["release"]]
        check(result["quality"] == grade == r["evaluation"]["quality"] and len(events) == 11
              and measurements(data, result, events) == r["metrics"], "score or release window")
        if k == "B":
            recovery(folder, r)
    print(folder.name, [(r["case"], r["task"][:8], r["quality"]) for r in rows])
    return rows


def history(records):
    h = read("reopened.json")
    fixtures, actual = h["temporary_sqlite"], h["workstation"]
    modes = {"matched", "rebuilt", "absent", "foreign", "stale", "mismatch"}
    check(len(fixtures) == 18 and {(r["grade"], r["media"]) for r in fixtures} ==
          {(grade, m) for grade in LABEL for m in modes}, "history coverage")
    check(any(r["waited_s"] >= 11 and r["grade"] == "NOT_ASSESSED" for r in fixtures), "timer test")
    cases = {r["task"]: r for r in records if r["case"] in ("A", "C", "B", "pause")}
    check(len(actual) == 3 * len(cases) and {(r["task"], r["media"]) for r in actual} ==
          {(t, m) for t in cases for m in ("matched", "rebuilt", "absent")}, "reopen coverage")
    for r in actual:
        check(r["display"] == cases[r["task"]]["display"]["summary"], "persisted result changed")
    for r in fixtures + actual:
        graded = r["grade"] != "NOT_ASSESSED"
        check(r["reopened"] and r["read_only"] and r["controls"] == 0 and
              r["display"][1] == LABEL[r["grade"]] and r["details"] == (graded and r["media"] == "matched")
              and ("测量明细暂不可用" in r["note"]) == (graded and not r["details"])
              and "正在采集" not in r["note"], "archive")
    controls = read("reference-tests.json")
    check(controls["revision"] == REV and controls["task"] == records[2]["task"] and len(controls["tests"]) == 13,
          "wrong baseline controls")
    for i, test in enumerate(controls["tests"]):
        check(test["quality"] == ("PASS" if i == 0 else "FAIL" if i == 1 else "NOT_ASSESSED")
              and test["metrics"] == test["details_saved"] == (i < 2), "baseline leaked a grade")


def clips(joint, whole, repeat):
    meta, player, offline = [read(p + ".json") for p in ("media-packages", "playback-validation", "offline-left")]
    check(meta["revision"] == player["revision"] == offline["revision"] == REV and
          offline["context_offline"] and not offline["issues"] and len(offline["rows"]) == 6, "offline")
    for r, v in zip(joint, player["rows"], strict=True):
        check(r["task"] == v["task"] and v["controls"] == v["dropped"] == 0 and v["match"]
              and v["return_current"] and v["events"] == r["replay_events"], "read-only player")
        for kind in ("网页实录", "相机原片"):
            f, = [f for f in meta["left"]["files"] if f["task"] == r["task"] and f["kind"] == kind]
            clip, = [c for c in offline["rows"] if c["file"] == f["file"]]
            check(clip["task"] == r["task"] and clip["sha256"] == f["sha256"] and clip["ended"] and
                  clip["fullscreen"] and clip["dropped"] == 0 and clip["switch_ms"] < 10000 and
                  abs(clip["seek_s"] - f["duration_s"]/2) < .04, "backup clip")
            if kind == "相机原片":
                check(f["sha256"] == v["video_sha256"] and v["decoded"] == clip["total"], "camera bytes")
    for records, key in ((whole, "whole"), (repeat, "repeat")):
        pack = meta[key]
        check(not pack["playback"]["issues"], key + " playback")
        for r, v, movie in zip(records, pack["videos"], pack["playback"]["rows"], strict=True):
            check(v["task"] == r["task"] and v["sha256"] == r["video_sha256"] and movie["src"] == v["file"]
                  and movie["ended"] and movie["total"] == r["camera_frames"] + 20 and not movie["dropped"],
                  "fold clip")


def main():
    hashes()
    checks, display = read("checks.json"), read("display.json")
    check(checks["revision"] == display["revision"] == REV and len(checks["passed"]) == 11
          and checks["status"] == "automated checks passed" and len(display["rows"]) == 11, "delivery")
    auto, joint = [sleeve(b, display["rows"]) for b in ("web-check", "web-joint")]
    sources = read("fold-check/results.json")["source_sha256"]
    check(set(SOURCES) <= set(sources) and len(sources) == 34, "source inventory")
    approved = revision_sources(REV, tuple(sources))
    check(all(v in approved[k] for k, v in sources.items()), "runtime files")
    regular = garment(HERE / "fold-check", "fold-check", sources)
    stress = garment(HERE / "fold-stress", "fold-stress", sources)
    repeat = garment(HERE / "repeat", "fold-check", sources)
    rows = auto + joint + regular + stress + repeat
    for field in ("task", "trial"):
        check(len({r[field] for r in rows}) == len(rows), "duplicate " + field)
    history(regular + stress + repeat)
    check(regular[2]["quality"] == "PASS" and repeat[2]["quality"] == "FAIL"
          and repeat[2]["metrics"]["reasons"] == ["sleeve"], "mixed B results")
    old = read("legacy-history.json")
    prior = read("../whole-1218/b6ec7f5/results.json")
    expected = {prior["batches"][key]["records"][-1]["task"] for key in ("abc", "repeat2")}
    check(old["runtime"] == REV and old["source"] == prior["revision"] and len(old["workstation"]) == 6
          and {(r["task"], r["media"]) for r in old["workstation"]} ==
          {(task, mode) for task in expected for mode in ("matched", "rebuilt", "absent")}
          and all(r["grade"] == "PASS" and r["read_only"] and not r["controls"] and r["reopened"]
                  and r["details"] == (r["media"] == "matched") for r in old["workstation"]), "old B history")
    clips(joint, regular, repeat)
    restarts = read("restart.json")["rows"]
    check([r["mode"] for r in restarts] == ["demo", "stream", "rebind"] and
          all(r["launch"]["commit"] == REV and r["safe"] and r["verified"] and not r["pageErrors"]
              and not r["replay_intents"] and r["visible_live_labels"] >= 3 for r in restarts), "restart")
    d, c = read("software.json")["rows"]
    check(d["return_events"][-1]["event"] == "VALIDATION_ACCEPTED" and d["result"]["manual"]
          and any(r["event"] == "VALIDATION_REJECTED" for r in d["return_events"])
          and c["stop"] == "UNCONFIRMED" and not c["sent"] and
          all(r["history_matches"] and not r["read_only_actions"] for r in (c, d)), "software")
    print("SHA-256, same-cuff recovery, evaluation, archive and media checks passed")


if __name__ == "__main__":
    main()
