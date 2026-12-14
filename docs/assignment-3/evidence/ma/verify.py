"""Cross-check public evidence and explore seeded control sequences without the simulator."""
import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))


def check(value, reason):
    if not value:
        raise ValueError(reason)


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def explore():
    from a3.core.demo import Lab
    from a3.core.fixtures import intent

    states, operations = Counter(), Counter()
    frequency = dict(START=.45, ADJUST=.12, TERMINATE=.034, PAUSE=.065, TAKE_CONTROL=.26,
                     ASK_HELP=.2, RESUME=.15, CANCEL_START=.10, RETURN=.13)
    for seed in range(60):
        rng = random.Random(seed)
        with Lab("ABDE"[seed % 4]) as x:
            engine = x.e
            known = set()
            previous_task, attempts = None, 0
            for _ in range(180):
                rt, v = engine._rt, engine._rt.view()
                states[v["state"]] += 1
                if previous_task and v["task_id"] == previous_task:
                    check(v["attempts"] >= attempts, "attempts refunded")
                previous_task, attempts = v["task_id"], v["attempts"]
                check(0 <= attempts <= 3, "attempt cap")
                if v["state"] in ("PAUSED", "TERMINATED", "COMPLETED", "FAILED", "WAITING_ASSISTANCE"):
                    check(v["authority"] == "NONE", "unexpected authority")
                if v["stop"] not in ("CONFIRMED", "NOT_REQUESTED"):
                    blocked = {"START", "ADJUST", "TAKE_CONTROL", "RESUME"}
                    check(v["authority"] == "NONE" and not set(v["allowed"]) & blocked, "stop lock")
                if v["state"] == "COMPLETED":
                    check(v["stop"] == "CONFIRMED" and len(rt.t.stages) == 3, "premature success")
                if rt.accepted:
                    known.add(rt.accepted["command_id"])
                before = len(x.a.executed)
                controls = []
                for action in v["allowed"]:
                    if rng.random() >= frequency[action]:
                        continue
                    kwargs = {"START": dict(prepared=rng.random() > .1, profile_version="shirt-1"),
                              "CANCEL_START": dict(request_id=v["request_id"]),
                              "ADJUST": dict(adjustment_id="realign")}.get(action, {})
                    req = intent(v, action, **kwargs)
                    if engine.submit(req, x.user)["disposition"] == "QUEUED":
                        controls.append(action)
                    if rng.random() < .35:
                        check(engine.submit(req, x.user)["disposition"] == "DUPLICATE", "idempotency")
                x.clock.advance(rng.choice([.02, .05, .05, .1, .21]))
                engine.heartbeat(x.user)
                engine.tick()
                if before != len(x.a.executed):
                    o = x.a.executed[-1]
                    check(len(x.a.executed) == before+1 and o["command_id"] in known, "missing acceptance")
                    known.remove(o["command_id"])
                    check(not set(controls) & {"TERMINATE", "PAUSE", "RETURN"}, "priority failure")
                    check(o["task_id"] == rt.t.task_id and o["control_generation"] == rt.generation,
                          "cross-task or old generation")
                    check(x.clock() <= o["valid_until_wall_s"], "expired operation")
                    operations[o["operation"]] += 1
    return dict(seeds=60, ticks=sum(states.values()), states=dict(states), operations=dict(operations))


def evidence():
    from a3.core.replay import stats
    from a3.core.study import summarize, pilot_draft

    p1 = read("p1.json")
    check(len(p1["cases"]) == 10 and all(c["guarded"] == c["expected"] for c in p1["cases"]),
          "authorization case mismatch")
    check(sum(c["acceptance_only"]-c["expected"] for c in p1["cases"]) == 3, "comparator mismatch")
    for name, count in (("before", 1), ("after", 0)):
        record = read("p1-"+name+".json")
        check(sum(o["operation"] == "RECOVERY" for o in record["observed_orders"]) == count
              and record["dispatches"] == count and record["attempts"] == 1, "storage fault mismatch")
    alerts = read("p1-stale.json")
    check([r["dispatched"] for r in alerts["challenges"]] == [1, 0, 0, 0], "clock experiment")
    handoff = read("handoff-B.json")
    check(len(handoff["messages"]) == 17 and all(r["message"]["task_id"] == handoff["task_id"]
                                               for r in handoff["messages"]), "handoff identities")
    p2, conflict = read("p2-replay.json"), read("p2-conflict.json")
    for method in p2["methods"]:
        totals = [r["by_method"][method["method"]] for r in p2["results"].values()]
        check(sum(r["observations"] for r in totals) == 958, "replay inputs")
        check(sum(r["supported"] for r in totals) == 148, "eligible phases")
        check(sum(r["counts"]["WINDOW_WARMUP"] for r in totals) == 20, "warmup")
    gaps = [gap for r in p2["results"].values() for gap in r["disagreements"]]
    check(len(gaps) == 1 and gaps[0]["observation_id"] == conflict["observation_id"], "replay gap")
    for row in conflict["results"]:
        expected = gaps[0]["methods"][row["method"]]
        check(row["status"] == expected["status"] and abs(row["score"]-expected["score"]) < 1e-5,
              "conflict bridge mismatch")
    isolated = ("t18-cold", "t18-overlap-1", "t18-overlap-2", "t18-overlap-3", "t18-rms")
    for stem in ("t18", "t18-polling-paired", *isolated):
        suffix = "-decisions" if stem == "t18" else ""
        summary = read(stem+".json")
        with (HERE / (stem+suffix+".csv")).open(encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        check(len(rows) == summary["decisions"] == (292 if stem == "t18-rms" else 128),
              "timing denominator")
        check(len({(v["run"], v["sequence_no"]) for v in rows}) == len(rows), "duplicate timing")
        check(Counter(v["status"] for v in rows) == summary["statuses"], "different timeouts")
        check(stats([float(v["elapsed_ms"]) for v in rows]) == summary["decision_timing"], "quantiles")
        check(all(float(v["age_dispatch_ms"] or 0) <= 1000 for v in rows), "late authorization")
        decisions = [v for v in rows if v["status"] != "WINDOW_WARMUP"]
        check(len(decisions) == 128 and summary["unusable"] == 6 and
              sum(v["status"] == "FINDING" for v in decisions) == 122, "decision statuses")
        if stem in isolated:
            delays = [v for v in rows if v["status"] == "DECISION_TIMEOUT"]
            check(len(delays) == 3 and all(1900 <= float(v["worker_exit_ms"]) <=
                  float(v["worker_deadline_ms"]) <= float(v["elapsed_ms"]) <= 2000
                  for v in delays), "isolated timeout or missing process exit")
            check(summary["worker_exit_ms"] == [float(v["worker_exit_ms"]) for v in delays]
                  and summary["timeout_observed_ms"] == [float(v["worker_deadline_ms"]) for v in delays]
                  and summary["injected_case_motion_count"] == 0, "exit summary")
        if stem == "t18-rms":
            ref = summary["historical_inputs"]
            check(ref["unique_frames"] == 14 and ref["trial_id"] in p2["results"] and
                  ref["calibration"] == p2["methods"][1]["calibration"], "RMS input identity")
            check(stats([float(r["elapsed_ms"]) for r in decisions]) ==
                  summary["non_warmup_timing"], "RMS timing")
    check(pilot_draft() == read("p4-pilot-draft.json"), "draft changed")
    check(summarize("pilot") == read("p4-pilot-gap.json"), "pilot gap")
    check(summarize("formal") == read("t17-formal-gap.json"), "formal gap")


def joined_evidence():
    from a3.core.detectors import identity

    joint = read("joint-results.json")
    updated = read("joint-v2.json")
    check(updated["transport"] == joint["transport"] and updated["timing"] == joint["timing"],
          "changed transport or timing guarantees")
    check(updated["source"] == "synthetic" and updated["evaluation_eligible"] is False
          and len(updated["cases"]) == 4, "updated browser scope")
    for initial, current in zip(joint["cases"], updated["cases"]):
        check(current["adapter"] == "zhang-gate/2" and all(
            current[k] == initial[k] for k in ("case", "state", "stop", "reason", "result", "attempts", "attempts_left")
        ), "changed browser outcome")
        if current["case"] != "A":
            check(current["finished"] == initial["finished"], "changed number of finished actions")
    check(joint["source"] == "synthetic" and joint["evaluation_eligible"] is False, "web source")
    cases = joint["cases"]
    check([(c["case"], c["state"], c["stop"]) for c in cases] == [
        ("A", "TERMINATED", "CONFIRMED"), ("B", "COMPLETED", "CONFIRMED"),
        ("C", "FAILED", "UNCONFIRMED"), ("D", "COMPLETED", "CONFIRMED")], "web outcomes")
    check(all(c["adapter"] == "zhang-gate/1" and c["result"]["quality"] == "NOT_ASSESSED"
              and c["attempts"] + c["attempts_left"] == 1 for c in cases), "adapter or eligibility")
    _, recovery, timeout, manual = cases
    check(recovery["finished"] == 4 and recovery["attempts"] == 1
          and recovery["result"]["local_recovery"] == "HELD", "recovery")
    check(timeout["reason"] == "REST_TIMEOUT" and len(timeout["halt_reasons"]) == 1
          and not timeout["sent"], "timeout")
    check(manual["finished"] == 5 and manual["result"]["manual"]
          and manual["result"]["autonomous_success"] is False, "manual intervention")
    stops = joint["transport"]
    check(len(stops) == 8 and {(r["case"], r["control"]) for r in stops}
          == {(c, k) for c in "AB" for k in ("PAUSE", "TERMINATE", "UI_LOST", "DEVICE_LOST")}, "stop cases")
    check(all(r["new_dispatches"] == 0 and r["halts"] == 1 and r["ticks"] == 100 for r in stops), "stop order")
    timing = joint["timing"]
    check(len(timing) == 4 and {(r["fixture"], r["action"]) for r in timing}
          == {(f, k) for f in ("Lab", "Bench") for k in ("START", "RESUME")}, "timing cases")
    check(all(r["offsets"] == r["completed"] == 32 and r["step_ms"] == 50 for r in timing), "timing sweep")
    diagnostic = read("p4-diagnostic.json")
    check(diagnostic["draft_json_sha256"] == identity(read("p4-pilot-draft.json"))
          and diagnostic["input_json_sha256"] == "02f296bfa660af89f1484134b94b6b1798d335fe4b24bb314157579a01e0e7e5",
          "diagnostic data changed")
    check(diagnostic["verified_pairs"] == 0 and not diagnostic["evaluation_eligible"]
          and not diagnostic["frozen"] and all(diagnostic[k] is None for k in
                                                ("whole_task_success", "final_help_rate", "user_wait_s")),
          "unsupported diagnostic claims")
    ids = list(diagnostic["excluded_diagnostics"])
    for condition in ("normal", "left_release"):
        for method in ("none", "fixed"):
            cell = diagnostic["cells"][condition][method]
            check(cell["n"] == len(cell["trials"]) == sum(cell["outcomes"].values()) == 3, "pilot cell")
            ids.extend(cell["trials"])
    check(len(ids) == len(set(ids)) == 15, "trial overlap")
    left = diagnostic["cells"]["left_release"]
    check(left["none"]["outcomes"] == {"HELP": 3} and left["none"]["after_check"] == [0] * 3
          and left["fixed"]["outcomes"] == {"RECHECK_REQUIRES_REVIEW": 3}
          and left["fixed"]["verify_observable"] == {"UNKNOWN": 3}
          and left["fixed"]["verify_reference"] == {"HELD": 3}, "diagnostic endpoints")
    gap = left["fixed"]["medians_s"]["wall_duration_s"] - left["none"]["medians_s"]["wall_duration_s"]
    check(round(gap, 7) == diagnostic["release_wall_median_gap_s"], "diagnostic median gap")
    return {"browser_cases": len(cases), "stop_cases": len(stops),
            "timing_cases": sum(r["completed"] for r in timing), "unscored_local_trials": 12}


def documents():
    import runpy
    import zipfile

    count = 0
    for page in HERE.glob("*.md"):
        for ref in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            if ref.startswith(("https://", "#")):
                continue
            check((HERE / unquote(ref.split("#")[0])).exists(), "missing local link "+ref)
            count += 1
    for name in ("sequence", "logical", "deployment"):
        root = ElementTree.parse(HERE / (name+".svg")).getroot()
        check(root.get("viewBox"), "missing figure viewBox")
    summary = (HERE/"report.md").read_text(encoding="utf-8").split("## 1 Summary")[1].split("## 2")[0]
    renderer = runpy.run_path(str(HERE/"brief.py"))
    check(renderer["build"]().encode("utf-8") == (HERE/"Group3_A3_Ma_Review.html").read_bytes(),
          "regenerate the offline brief after evidence changes")
    with zipfile.ZipFile(HERE/"Group3_A3_Ma_Integration_Draft.docx") as word:
        check(word.testzip() is None, "unreadable Word package")
        document = ElementTree.fromstring(word.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        tables, figures = len(document.findall(".//w:tbl", ns)), len(document.findall(".//w:drawing", ns))
        check(tables == 10 and figures == 3, "incomplete integration draft")
        body = " ".join(document.itertext())
        check(" ".join(summary.split()) in " ".join(body.split()), "Word and Markdown summaries diverged")
        regression = read("regression.json")
        counts = set(regression["core_tests_passed"].values())
        check(len(counts) == 1 and len(regression["core_tests_passed"]) == 3, "core regression")
        for value in (f"{counts.pop()} tests", f"{regression['full_suite_windows_python39']} tests",
                      f"{read('p4-diagnostic.json')['release_wall_median_gap_s']:.2f} s"):
            check(value in body, "outdated Word evidence " + value)
    return dict(local_links=count, summary_words=len(summary.split()), offline_brief="matches",
                draft_tables=tables, draft_figures=figures)


if __name__ == "__main__":
    evidence()
    print(json.dumps({"exploration": explore(), "joined": joined_evidence(), "documents": documents()}, indent=2))
