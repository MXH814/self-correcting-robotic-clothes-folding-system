"""Reconcile one camera lease through IPC, inference and the recovery window."""
from a3.core.detectors import number
from a3.core.guards import fresh
from a3.core.runtime import INPUT_REASONS
from .verify_rest import check


def unique(rows, field):
    index = {r[field]: r for r in rows}
    check(len(index) == len(rows), "duplicate " + field)
    return index


def verify_frames(trace, feedback, events, photos):
    """Return timings including VERIFY observations which never produce orders."""
    captures = unique([r for r in trace if "rgb" in r], "rgb")
    frames = unique([r for r in trace if "observation" in r], "observation")
    orders = unique([r["order"] for r in trace if r.get("order", {}).get("operation") == "OBSERVE"],
                    "command_id")
    packets = [m for m in feedback if m["event"] == "OBSERVATION"]
    observations = unique([m["observation"] for m in packets], "observation_id")
    check(captures.keys() == frames.keys() == observations.keys(), "camera inventory")
    check(list(orders) == [m["command_id"] for m in packets], "observation order")

    def details(kind):
        return [r["details"] for r in events if r["event"] == kind]

    journal = unique(details("OBSERVATION"), "observation_id")
    check(journal.keys() <= observations.keys(), "unknown observation")
    decisions = unique(list(journal.values()), "decision_id")
    scores = unique(details("SCORE_FINISHED"), "decision_id")
    findings = unique(details("FINDING"), "decision_id")
    starts = unique(details("DECISION_STARTED"), "decision_id")
    unusable = unique(details("UNUSABLE"), "decision_id")
    check(scores.keys() <= starts.keys() <= decisions.keys(), "unbound score")
    check(findings.keys() <= decisions.keys(), "unbound finding")
    decision_events = {kind: {e["details"]["decision_id"]: e for e in events if e["event"] == kind}
                       for kind in ("OBSERVATION", "DECISION_STARTED", "SCORE_FINISHED", "FINDING")}
    permitted = {r["order"]["decision_id"] for r in details("ORDER_ACCEPTED")}
    check(permitted <= findings.keys(), "unscored order")
    report, window = [], []
    for msg in packets:
        obs, order = msg["observation"], orders[msg["command_id"]]
        oid = obs["observation_id"]
        frame, rgb = frames[oid], captures[oid]
        stamp = rgb["camera_start"]
        times = [order["requested_at"], stamp, rgb.get("rendered_at"), rgb.get("readback_at"),
                 rgb.get("saved_at"), rgb.get("video_at"), frame.get("encoder_at")]
        check(all(map(number, times)) and times == sorted(times)
              and stamp == frame["camera_start"] == obs["capture_wall_monotonic_s"]
              and obs["frame_id"] == obs["joint_ref"] == oid
              and frame["camera"] == obs["camera_ref"] == oid+".png" and frame["camera"] in photos
              and frame["purpose"] == order["purpose"]
              and all(msg[k] == order[k] for k in ("control_generation", "task_id")),
              "acquisition or encoder time")
        verification = order["purpose"] == "VERIFY"
        if oid not in journal:
            check(not verification, "VERIFY missing from journal")
            continue
        item = journal[oid]
        decision = item["decision_id"]
        check(all(item[k] == obs[k] for k in ("capture_wall_monotonic_s", "frame_id", "stage",
                                               "phase", "sim_time_s", "expected_hold"))
              and item.get("input_error") == obs.get("input_error"), "journal observation")
        if obs.get("input_error") is not None:
            cause = INPUT_REASONS.get(item["input_error"], "GRASP_EVIDENCE_INVALID")
            check(item["input_reason"] == cause and decision not in starts and decision not in findings
                  and any(h.get("help_observation_id") == oid and h["reason"] == cause
                          for h in details("HALT_REQUESTED")), "unbound input error")
            window.clear()
            continue
        if decision not in scores:
            check(not verification and not (obs["expected_hold"] and decision in findings), "missing score")
            continue
        score = scores[decision]
        entered, finished = score["started_at"], score["finished_at"]
        # IsolatedScorer reports a conservative upper bound on entry. It may
        # slightly exceed parent receipt time due to the READY round trip.
        stages = [indexed[decision] for indexed in decision_events.values() if decision in indexed]
        check(all(e["task_id"] == msg["task_id"] and e["control_generation"] == msg["control_generation"]
                  for e in stages)
              and all(a["sequence_no"] < b["sequence_no"] for a, b in zip(stages, stages[1:]))
              and frame["encoder_at"] <= stages[0]["wall_monotonic_s"] <= stages[1]["wall_monotonic_s"]
              <= score["submitted_at"] <= finished <= stages[2]["wall_monotonic_s"],
              "score sequence or generation")
        check(starts[decision]["observation_id"] == score.get("observation_id") == oid
              and stamp == score.get("capture_wall_monotonic_s")
              and frame["encoder_at"] <= score["submitted_at"] <= min(entered, finished)
              and entered-stamp == score["age_at_entry_s"], "score camera binding")
        accepted = decision in findings
        if accepted:
            check(findings[decision]["observation_id"] == oid and not score["error"]
                  and fresh(stamp, entered) and fresh(stamp, finished), "stale finding")
        else:
            check(decision in unusable and decision not in permitted, "missing unusable decision")
            if not fresh(stamp, entered):
                check(unusable[decision]["reason"] == "STALE_AT_INFERENCE", "stale inference")
        row = dict(observation_id=oid, decision_id=decision, purpose=order["purpose"],
                   camera_start=stamp, readback_at=rgb["readback_at"], saved_at=rgb["saved_at"],
                   video_at=rgb["video_at"], encoder_at=frame["encoder_at"],
                   submitted_at=score["submitted_at"], entered_at=entered, finished_at=finished,
                   age_at_entry_s=score["age_at_entry_s"], accepted=accepted)
        report.append(row)
        if verification:
            check(decision not in permitted and obs["expected_hold"], "VERIFY order")
            if accepted and findings[decision]["status"] == "NORMAL" and obs["hold"]["status"] == "HELD":
                window.append((decision, oid, obs["sim_time_s"], msg["control_generation"]))
            else:
                window.clear()
    for event in (r for r in events if r["event"] == "RECOVERY_VERIFIED"):
        proof = event["details"]
        last = window[-3:]
        check(len(last) == 3 and last[-1][:2] == (proof["decision_id"], proof["evidence"]["observation_id"])
              and all(p[3] == event["control_generation"] for p in last)
              and all(abs(b[2]-a[2]-.1) <= 1e-6 for a, b in zip(last, last[1:])), "VERIFY continuity")
    return report
