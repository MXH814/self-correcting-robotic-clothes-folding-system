"""Offline PR #50 handoff. Python 3.10+, Git history, no device or browser."""
from collections import Counter
import csv
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4]))
from tools.simulation.a3.compare_fold import compare, fingerprint
from tools.simulation.a3.fold_quality import measurements
from tools.simulation.a3.fold_rubric import assess, compare_reference
from tools.simulation.a3.review_fold import check_motion
from tools.simulation.a3.review_live import review
from tools.simulation.a3.verify_live import SOURCES, revision_sources
from tools.simulation.a3.verify_rest import check

REV = "ef254a0f70d3fe1f13d4763abec8e83e30f7e914"
PREV = "d8a162ff47f9aa8537118b5b5b2537e869da3f18"
LABEL = {"PASS": "合格", "FAIL": "不合格", "NOT_ASSESSED": "未评估"}


def read(path):
    return json.loads((HERE / path).read_bytes())


def table(path):
    with (HERE / path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def digest(path):
    return sha256((HERE / path).read_bytes()).hexdigest()


def inventory():
    paths = sorted(p.relative_to(HERE).as_posix() for p in HERE.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts and p != HERE/"SHA256SUMS.txt")
    check([digest(p)+"  "+p for p in paths] == (HERE/"SHA256SUMS.txt").read_text("utf8").splitlines(),
          "file inventory or digest changed")
    check(not any(Path(p).suffix.lower() in (".mp4", ".sqlite3", ".png", ".npy", ".log") for p in paths),
          "private file included")


def web(folder, revision):
    index = read(folder/"index.json")
    rows = review(folder/"records.zip", index, revision)
    if revision == REV:
        views = [v for v in read("display.json")["rows"] if v["batch"] == folder.name]
        records = table(folder/"cases.csv")
        clips = table(folder/"media.csv")
        for r, c, v, m, item in zip(rows, records, views, clips, index["rows"], strict=True):
            task, case = r["task"], r["case"]
            check(all(x["task"] == task and x["case"] == case for x in (c, v, m))
                  and c["trial"] == r["trial"] and int(c["events"]) == r["replay_events"]
                  and int(c["sent"]) == len(r["moves"]) and c["stop"] == r["stop"]
                  and c["requests"].split() == r["request_ids"], "case identity")
            check(v["browser_sha256"] == item["files"]["browser.json"] and v["read_only"]
                  and v["display"]["scores"] == v["display"]["summary"] == c["t08"].split(" / ")
                  and v["display"]["scores"][1] == "未评估", "display or replay")
            check(v["response"]["tasks"] == [task] and v["response"]["preview"]
                  and v["response"]["video"] == dict(task=task, frames=int(m["frame_count"]),
                                                    motion=bool(r["moves"]))
                  and v["downloads"] and all(d == dict(task=task, bytes=int(m["mp4_size"]),
                                                        sha256=m["mp4_sha256"]) for d in v["downloads"]),
                  "task video mismatch")
            if case == "C":
                check(not r["moves"] and not int(m["motion_frames"])
                      and "GRASP_SENSOR_UNAVAILABLE" in r["reasons"], "C moved or wrong help")
            if folder.name == "web-joint":
                check(v["driver"] == "observer" and v["controls"] == ["START", "TERMINATE"], "joint controls")
                clicks = [x[0] for x in v["clicks_ms"]]
                check(clicks.index("enter") < clicks.index("START") < clicks.index("TERMINATE")
                      < clicks.index("inspect") < clicks.index("saveVideo") < clicks.index("live")
                      and int(m["document_ms"]) < 300000, "operator sequence")
                gestures = {e[0] for e in v["player_ms"]}
                check({"playing", "seeked", "ended", "full", "exit"} <= gestures
                      and all(m[k] == "True" for k in ("played", "seeked", "fullscreen_seen", "fullscreen_exit_seen"))
                      and all(x["confirmed_ms"] <= 1000 for x in r["stops"]),
                      "playback actions or rest")
        for (r, s), entry in zip(((r, s) for r in rows for s in r["stops"]),
                                 table(folder/"stops.csv"), strict=True):
            check(entry["task"] == r["task"] and entry["request"] == s["request"]
                  and entry["command"] == s["command"] and entry["ack_seq"]
                  and all((float(entry[k]) if entry[k] else None) == s.get(k)
                          for k in ("ack_ms", "samples", "span_ms", "max_gap_ms", "confirmed_ms")), "stop CSV")
        for move, entry in zip((m for r in rows for m in r["moves"]), table(folder/"motions.csv"), strict=True):
            check(entry["command"] == move["command"] and entry["authorization"] == move["authorization_id"]
                  and entry["observation"] == move["observation_id"] and int(entry["steps"]) == move["steps"]
                  and entry["complete"] == str(move["completed"])
                  and float(entry["camera_age_ms"]) == move["camera_age_ms"] == move["age_ms"], "motion CSV")
    print(revision[:7], folder.name, len(rows), "tasks", sum(r["replay_events"] for r in rows), "events")
    return rows


def timing(row):
    stamp = row["camera_start"]
    times = [stamp, row["readback_at"], row["saved_at"], row["video_at"], row["encoder_at"], row["submitted_at"]]
    check(times == sorted(times) and row["entered_at"] >= times[-1] and row["finished_at"] >= times[-1]
          and row["entered_at"]-stamp == row["age_at_entry_s"], "entry timing")
    if row["accepted"]:
        check(max(row["entered_at"], row["finished_at"])-stamp <= 1., "expired proof accepted")


def controls():
    control = read("camera-controls.json")
    check(control["revision"] == REV, "wrong controls revision")
    fresh, delayed = control["fresh"], control["delayed"]
    for row in fresh["scores"] + delayed["scores"]:
        timing(row)
    check(len(fresh["scores"]) == 3 and all(r["accepted"] for r in fresh["scores"])
          and fresh["verified"] == 1 and fresh["recovery"] == "HELD" and fresh["state"] == "RUNNING",
          "fresh regrasp")
    check([s["accepted"] for s in delayed["scores"]] == [True, True, False, False, False]
          and not delayed["verified"] and delayed["recovery"] == "UNCONFIRMED"
          and delayed["reason"] == "THREE_UNUSABLE" and delayed["operations"] == ["HALT"], "stale regrasp")
    for i, (r, u) in enumerate(zip(delayed["scores"][2:], delayed["unusable"], strict=True), 1):
        check(.42 <= r["video_at"]-r["saved_at"] < 1 and .71 <= r["entered_at"]-r["submitted_at"] < 1
              and r["age_at_entry_s"] > 1 and r["decision_id"] == u["decision_id"]
              and u["count"] == i and u["reason"] == "STALE_AT_INFERENCE", "delayed input")
    reasons = {"OUTSIDE_CUFF": ("ORIGINAL_CUFF_UNCONFIRMED", "无法确认夹住的是原袖口"),
               "MISSING_MATERIAL_POINTS": ("MATERIAL_TRACKING_UNAVAILABLE", "材料点"),
               "MISSING_SENSOR": ("GRASP_SENSOR_UNAVAILABLE", "缺少抓持检测输入")}
    remaining = set(reasons)
    for r, ui in zip(control["assistance"], read("reopened.json")["assistance"], strict=True):
        code, label = reasons[r["fault"]]
        remaining.remove(r["fault"])
        waiting = r["before_termination"]
        check(ui["task"] == r["task"] == waiting["task_id"]
              and ui["observation"] == r["observation"] == waiting["help_observation_id"]
              and waiting["reason_code"] == waiting["help_reason"] == ui["reason"] == r["reason"] == code
              and waiting["state"] == "WAITING_ASSISTANCE" and waiting["allowed"] == ["TERMINATE"]
              and r["operations"] == ["HALT","HALT"] and r["reopened"] == "TERMINATED"
              and ui["read_only"] and ui["reopened"] and not ui["controls"] and ui["grade"] == "NOT_ASSESSED"
              and all(label in ui[k] for k in ("hint", "note", "history", "replay")), "lost assistance reason")
    check(not remaining, "missing control")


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


def garment(folder, batch, sources, revision=REV):
    report = read(folder / "results.json")
    check(report["launch"]["batch"] == batch and report["launch"]["commit"] == revision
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
        if k == "C":
            check(r["help_reason"] == "GRASP_SENSOR_UNAVAILABLE" and r["help_observation_id"]
                  and r["input_error"] == "MISSING_SENSOR" and "缺少抓持检测输入" in r["displayed_help"],
                  "C help record")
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
            verified = [f["observation"] for f in r["cuff"]["observations"] if f["purpose"] == "VERIFY"]
            check([s["observation_id"] for s in r["verify_timing"]] == verified
                  and r["cuff"]["verified"] == verified[-1] and len(verified) >= 3, "VERIFY identity")
            for s in r["verify_timing"]:
                timing(s)
            check(all(s["accepted"] for s in r["verify_timing"][-3:]), "invalid recovery")
            if revision == REV:
                pre, = r["preflight"]
                check(pre["observation_id"] == r["cuff"]["preflight"]
                      and pre["proof"] in {s["request"] for s in r["rest"]}
                      and pre["rest_steps"] >= 22 and pre["passive_steps"] == max(0,36-pre["rest_steps"]),
                      "unaligned recovery observation")
    print(folder.name, [(r["case"], r["task"][:8], r["quality"]) for r in rows])
    return rows


def preflight(source, version, bundle, trials):
    rows = read(HERE/bundle/"preflight.json")
    for label, row, meta in zip(("fold-check", "repeat"), rows, trials, strict=True):
        task, = [r for r in read(source/label/"results.json")["records"] if r["case"] == "B"]
        move, = [m for m in task["moves"] if m["operation"] == "RECOVERY"]
        stamp = row["raw_step_times_s"]
        extra = row["passive"]
        check(row["label"] == label and row["source_sha256"] == task["private_sha256"]["device.json"]
              and row["proof"] == task["rest"][2]["request"] and row["task"] == meta["task"]
              and row["trial"] == meta["trial"] and row["preflight"] == task["cuff"]["preflight"]
              and row["preflight"] == move["observation_id"]
              and len(stamp) == meta["stop_steps"][2] and all(a < b for a, b in zip(stamp, stamp[1:]))
              and len(extra) == (max(0, 36-len(stamp)) if version == REV else 0), "preflight binding")
        if version == REV:
            check(meta["passive_steps"] == [len(extra)] and len(stamp) >= 22, "preflight duration")
        last = stamp[-1]
        for sample in extra:
            check(last < sample["time"] and sample["fetched"] and sample["unchanged"]
                  and 0 <= sample["rad_s"] <= .01 and 0 <= sample["m_s"] <= .005,
                  "motion while waiting")
            last = sample["time"]
        check(last <= row["camera_start"] <= move["dispatch"] == row["recovery_dispatch"]
              and round(1000*(move["dispatch"]-stamp[-1]), 4) == row["dispatch_from_last_sample_ms"] <= 998,
              "recovery proof age")


def paired(source, version, bundle):
    report = read(HERE/bundle/"comparison.json")
    csv_rows = table(HERE/bundle/"landmarks.csv")
    preflight(source, version, bundle, report["B"]["trials"])
    check(set(report) == {"A", "B"} and len(csv_rows) == 16, "pair inventory")
    for case, result in report.items():
        data = []
        for key, meta in zip(("fold-check","repeat"), result["trials"], strict=True):
            recorded = read(source/key/"results.json")
            row, = [r for r in recorded["records"] if r["case"] == case]
            data.append(read(source/key/(case+".json")))
            cfg = meta["config"]
            check(recorded["launch"]["commit"] == cfg["revision"] == version and cfg["seed"] == 17
                  and cfg["dt"] == 1/60 and cfg["early_open"] == (case == "B")
                  and cfg["source"] == fingerprint(recorded["source_sha256"])
                  and cfg["flat"] == row["private_sha256"]["flat.npy"]
                  and cfg["faces"] == row["private_sha256"]["faces.npy"]
                  and row["task"] == meta["task"] and row["trial"] == meta["trial"]
                  and row["state"] == meta["state"] and row["stop"] == meta["stop"]
                  and row["help_requested"] == meta["result"]["help_requested"]
                  and row["local_recovery"] == meta["result"]["local_recovery"]
                  and row["autonomous_success"] == meta["result"]["autonomous_success"]
                  and not meta["eligible"], "matched configuration or label")
            compare_reference(row["baseline"], data[-1])
            if case == "B":
                check(meta["preflight"][0]["observation_id"] == row["cuff"]["preflight"], "preflight id")
        check(compare(case, result["trials"], data) == result, "T16 recomputation")
        actual = [r for r in csv_rows if r["case"] == case]
        check(actual == [{k:str(v) for k,v in r.items()} for r in result["landmarks"]], "paired CSV")
        print(version[:7], "T16", case, result["verdict"], "delta/W0", max(r["delta"] for r in result["landmarks"]))


def latency(batches, folder=Path(".")):
    data = read(folder / "latency.json")
    records = table(folder / "inference.csv")
    sends = table(folder / "dispatch.csv")
    manual = folder.name == "web-joint"
    summary = data["observed" if manual else "automatic"]
    times = sorted(float(r["elapsed_ms"]) for r in records)
    by_id = {r["decision"]: r for r in records}
    check(len(records) == len(by_id) == summary["count"] == (14 if manual else 223)
          and Counter(r["status"] for r in records) == summary["status"]
          and summary["status"].get("DECISION_TIMEOUT", 0) == (0 if manual else 6)
          and data["revision"] == REV, "T18 coverage")
    tasks = {(name, r["case"]): r for name, rows in batches.items() for r in rows}
    for name, stats in [(None, summary), *data["batches"].items()]:
        subset = [r for r in records if not name or r["batch"] == name]
        elapsed = sorted(float(r["elapsed_ms"]) for r in subset)
        check(stats["count"] == len(subset) and Counter(r["status"] for r in subset) == stats["status"]
              and stats["max_entry_ms"] == max(float(r["age_entry_ms"]) for r in subset if r["age_entry_ms"]),
              "timing population")
        for p in (50, 95):
            check(elapsed[ceil(p*len(elapsed)/100)-1] == stats[f"p{p}_ms"], "timing percentile")
    for r in records:
        check(r["task"] == tasks[r["batch"], r["case"]]["task"] and r["observation"], "score identity")
        if r["status"] == "DECISION_TIMEOUT":
            check(r["case"] == "deadline" and float(r["worker_exit_ms"]) <= 2000 and not r["entered_at"]
                  and not r["age_dispatch_ms"], "scorer deadline")
            continue
        # The process handshake returns a conservative upper bound on entry.
        # It can slightly exceed the time at which the parent received the result.
        stamps = [float(r[k]) for k in ("camera_start", "readback_at", "png_at", "video_at",
                                        "encoder_at", "submitted_at", "entered_at")]
        check(stamps == sorted(stamps) and round(1000*(stamps[-1]-stamps[0]), 4) == float(r["age_entry_ms"])
              and float(r["finished_at"]) >= stamps[-2] and r["status"] == "FINDING"
              and max(float(r["finished_at"]), stamps[-1]) - stamps[0] <= 1., "inference age")
    for (name, case), task in tasks.items():
        if case != "B":
            continue
        frames = [r for r in records if r["task"] == task["task"] and r["purpose"] == "VERIFY"]
        check(len(frames) == len({f["observation"] for f in frames}) == 3
              and all(f["status"] == "FINDING" and not f["age_dispatch_ms"] for f in frames), "VERIFY chain")
        if "verify_timing" in task:
            for item, row in zip(task["verify_timing"], frames, strict=True):
                check(item["observation_id"] == row["observation"] and item["decision_id"] == row["decision"]
                      and item["saved_at"] == float(row["png_at"])
                      and all(item[k] == float(row[k]) for k in ("camera_start", "readback_at", "video_at",
                          "encoder_at", "submitted_at", "entered_at", "finished_at")), "VERIFY association")
    moves = {m["command"]: m for r in tasks.values() for m in r["moves"]}
    check(len(sends) == data["motions"] == len(moves) == len({r["command"] for r in sends})
          and max(float(r["age_device_ms"]) for r in sends) == data["max_dispatch_age_ms"],
          "dispatch coverage")
    for row in sends:
        m = moves[row["command"]]
        age = float(row["dispatch"])-float(row["camera_start"])
        check(row["task"] == m["task"] == tasks[row["batch"], row["case"]]["task"]
              and row["decision"] == m["decision_id"] and row["observation"] == m["observation_id"]
              and row["operation"] == m["operation"] and 0 <= float(row["age_core_ms"]) <= 1000
              and 0 <= age <= .998 and round(1000*age, 4) == float(row["age_device_ms"]), "device lease")
        if row["expected_hold"] == "True":
            score = by_id[row["decision"]]
            check(score["camera_start"] == row["camera_start"] and score["phase"] == row["phase"]
                  and score["observation"] == row["observation"] and score["task"] == row["task"]
                  and score["age_dispatch_ms"] == row["age_core_ms"], "dispatch on different observation")
        else:
            check(row["expected_hold"] == "False" and row["phase"] == "OTHER"
                  and row["decision"] not in by_id and m["operation"] == "NORMAL", "unexpected unscored move")
    check(len(data["cancelled"]) == (0 if manual else 1), "cancelled decision missing")
    for r in data["cancelled"]:
        events = r["events"]
        check(r["task"] == tasks["web-check", "pause"]["task"] and r["action"] == "USER_PAUSE"
              and r["decision"] not in by_id and not r["dispatched"]
              and all(d["decision"] != r["decision"] for d in sends)
              and [e["event"] for e in events] == ["DECISION_STARTED", "HALT_REQUESTED", "LATE_SCORE_DISCARDED"]
              and all(a["at"] < b["at"] and a["seq"] < b["seq"] for a, b in zip(events, events[1:])),
              "pause cancellation")
    print(folder.name or "automatic", "timed", len(times), "cancelled", len(data["cancelled"]),
          "dispatches", len(sends))


def reliability(batches):
    expected = {r["task"]: (name, r) for name, rows in batches.items() for r in rows}
    report = read("device-timing.json")
    check(report["revision"] == REV and len(report["rows"]) == len(expected) == 22
          and {x["task"] for x in report["rows"]} == set(expected), "device timing coverage")
    for x in report["rows"]:
        batch, r = expected[x["task"]]
        stops = r.get("stops", r.get("rest"))
        measured = {s["request"] for s in stops}
        requested = {s["request"] for s in x["halts"]}
        missing = {s["reason"] for s in x["halts"] if s["request"] not in measured}
        check((x["batch"], x["case"], x["trial"]) == (batch, r["case"], r["trial"])
              and x["heartbeat_sent"] >= x["heartbeat_received"] > 0
              and all(x[k] >= 0 for k in ("max_send_gap_ms", "max_receive_gap_ms", "max_rgb_read_ms",
                                          "max_png_ms", "max_writer_ms", "max_motion_writer_ms"))
              and measured <= requested and len(requested) == len(x["halts"])
              and missing == ({"ADAPTER_DISCONNECTED"} if r["case"] == "disconnect" else set())
              and all(s["last_heartbeat_at"] is None or s["last_heartbeat_at"] <= s["accepted_at"]
                      for s in x["halts"]), "stop or heartbeat timing")
    old = read("disconnect-e7c11538.json")
    failed, = [f for f in read(HERE.parent/"final-f7de19c"/"exceptions.json")["excluded_attempts"]
               if f["task"] == old["task"]]
    t = {x["event"]: x["wall_s"] for x in old["timeline"]}
    anchor = t["last_heartbeat_received"]
    check(old["commit"] == failed["launch"]["commit"] and failed["db_sha256"] == old["local_sha256"]["events.sqlite3"]
          and old["state"] == failed["state"] == "FAILED" and old["stop"] == failed["stop"] == "UNCONFIRMED"
          and not old["ack_received"] and not old["rest_confirmed"] and old["device_only_samples"] == 26
          and list(t.values()) == sorted(t.values()) and t["disconnect_halt_accepted"] - anchor >= 1
          and all(round((i["wall_s"]-anchor)*1000, 4) == i["ms_from_last_heartbeat"] for i in old["timeline"]),
          "natural disconnect timeline")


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
    check(controls["revision"] == REV and controls["task"] == records[0]["task"] and len(controls["tests"]) == 13,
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
              and v["return_current"] and v["events"] == r["replay_events"]
              and {"playing", "seeked", "ended", "full", "exit"} <= {e[0] for e in v["player_events"]},
              "read-only player")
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


    pair = meta["historical"]
    check(pair["revision"] == read(HERE.parent/"final-f7de19c"/"checks.json")["revision"]
          and pair["playback"]["offline"] and not pair["playback"]["issues"]
          and pair["playback"]["sync_s"] < .2, "historical pair")
    for folder, video in zip(("fold-check", "repeat"), pair["videos"], strict=True):
        b, = [r for r in read(HERE.parent/"final-f7de19c"/folder/"results.json")["records"] if r["case"] == "B"]
        check(video["task"] == b["task"] and video["quality"] == b["quality"]
              and video["sha256"] == b["video_sha256"], "historical B identity")
    for target, players in zip((4, 5.6, 37.3), pair["playback"]["rows"], strict=True):
        for movie, data in zip(pair["videos"], players, strict=True):
            check(data[0] == movie["file"] and abs(data[1]-target) < .05 and data[3:] == [640, 480],
                  "historical markers")


def launches():
    summary = read("restart.json")
    rows = summary["rows"]
    check(summary["revision"] == REV and [r["mode"] for r in rows] == ["demo", "stream", "rebind"]
          and len({r["task"] for r in rows}) == len({r["trial"] for r in rows}) == 3, "restart coverage")
    marks = {}
    for r in rows:
        mark = dict(r["marks"])
        marks[r["mode"]] = mark
        check(r["launch"]["commit"] == REV and r["safe"] and r["verified"] and not r["pageErrors"]
              and not r["replay_intents"] and r["visible_live_labels"] >= 3 and r["preview"]
              and r["video"] == r["task"] and all(m["task"] in (None, r["task"]) for m in mark.values())
              and mark["terminal"]["state"] == "TERMINATED" and mark["terminal"]["stop"] == "CONFIRMED",
              "restart, identity or replay")
        for layout in r["layout"]:
            check(layout["fits"] and layout["aspect"] and not layout["scroll"]
                  and all(c["fits"] and c["hit"] for c in layout["controls"]), "viewport")
    demo, stream, rebind = rows
    check(not marks["demo"]["not prepared"]["task"]
          and marks["demo"]["not prepared"]["reason"] == "PREPARATION_REQUIRED"
          and marks["demo"]["home"]["task"] == marks["demo"]["returned"]["task"] == demo["task"],
          "home or preparation check")
    check(stream["since_frame_ms"] > 1000 and stream["intents"] == ["START", "TERMINATE"]
          and [marks["stream"][k]["camera"] for k in ("first live frame", "no new frame",
                                                       "camera only", "stream restored")] ==
          ["实时", "画面暂未更新", "相机连接中断", "实时"]
          and all(marks["stream"][k]["stop"] == "NOT_REQUESTED" for k in ("no new frame", "camera only")),
          "camera-only outage")
    check(rebind["intents"] == ["START", "PAUSE", "RESUME", "TERMINATE"]
          and not marks["rebind"]["offline return"]["allowed"]
          and marks["rebind"]["rebound"]["state"] == "PAUSED"
          and "RESUME" in marks["rebind"]["rebound"]["allowed"]
          and marks["rebind"]["resumed"]["state"] == "RUNNING", "resume without rebind")
    first, = read("exceptions.json")["excluded_attempts"]
    check(first["launch"]["commit"] == REV and first["preview"] and not first["task_frame_headers"]
          and first["task"] not in {r["task"] for r in rows}
          and first["state"] == "TERMINATED" and first["stop"] == "CONFIRMED", "outage attempt")


def main():
    inventory()
    checks = read("checks.json")
    check(checks["revision"] == read("display.json")["revision"] == REV and len(checks["passed"]) == 11
          and checks["status"] == "automated checks passed", "delivery")
    rows = []
    for key in ("d8a162f", "149df6a"):
        root = HERE/"diagnostic"/key
        version = read(root/"checks.json")["revision"]
        check(version.startswith(key), "wrong intermediate revision")
        rows += web(root/"web-check", version)
    auto, joint = [web(HERE/name, REV) for name in ("web-check","web-joint")]
    rows += auto + joint
    for root, version in ((HERE/"diagnostic"/"d8a162f", PREV), (HERE, REV)):
        sources = read(root/"fold-check"/"results.json")["source_sha256"]
        check(set(SOURCES) <= set(sources) and len(sources) == 34, "source inventory")
        approved = revision_sources(version, tuple(sources))
        check(all(v in approved[k] for k, v in sources.items()), "runtime files")
        regular = garment(root/"fold-check", "fold-check", sources, version)
        stress = garment(root/"fold-stress", "fold-stress", sources, version)
        repeat = garment(root/"repeat", "fold-check", sources, version)
        rows += regular + stress + repeat
    for k in ("task", "trial"):
        check(len({r[k] for r in rows}) == len(rows), "duplicate "+k)
    paired(HERE.parent/"final-f7de19c", "f7de19c67d396910878e83020e3e807102acbd3a", "t16-f7de19c")
    paired(HERE/"diagnostic"/"d8a162f", PREV, "t16-d8a162f")
    paired(HERE, REV, "t16")
    controls()
    batches = {"web-check": auto, "fold-check": regular, "repeat": repeat, "fold-stress": stress}
    latency(batches)
    latency({"web-joint": joint}, Path("web-joint"))
    reliability({**batches, "web-joint": joint})
    history(regular + stress + repeat)
    clips(joint, regular, repeat)
    launches()
    check(read("software.json")["revision"] == REV, "software version")
    d, c = read("software.json")["rows"]
    check(d["return_events"][-1]["event"] == "VALIDATION_ACCEPTED" and d["result"]["manual"]
          and any(r["event"] == "VALIDATION_REJECTED" for r in d["return_events"])
          and c["stop"] == "UNCONFIRMED" and not c["sent"] and
          all(r["history_matches"] and not r["read_only_actions"] for r in (c, d)), "software")
    print("Evidence and arithmetic verified. Read T16 verdicts separately.")


if __name__ == "__main__":
    main()
