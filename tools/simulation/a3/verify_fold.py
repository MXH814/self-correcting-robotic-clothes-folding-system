"""Rebuild Isaac whole-garment results from one run. Never send a command."""
import argparse
from hashlib import sha256
import json
from math import dist, fsum
import re
from pathlib import Path
from typing import NamedTuple

import numpy as np

from a3.adapter.fold import CAPABILITIES_SHA256, STAGES, capabilities
from a3.adapter.sleeve import JOINTS, PROFILE, TIME_MARGIN_S
from a3.core.assembly import capability_id
from a3.core.guards import goal_matches, observation_error, proposal_error, scene_error
from . import conveyor, cuff
from .landmarks import landmarks
from .fold_motion import SETTLE_TICKS, check_path, sequence
from .fold_quality import Contour, SAMPLE_COUNT, STRIDE, bind_evaluation, endpoint, sane
from .pads import MATERIAL, MODEL, PICK
from .review_fold import check_motion
from .verify_frames import verify_frames
from .verify_live import (SOURCES, check_ids, check_joint_assistance, check_requests,
                          check_terminal_views, check_transport, read_ledger)
from .verify_rest import check, load, speeds
from .whole_scene import EXTRA_FILES, PREFLIGHT_STEPS, REST_STEPS

NAMES = {"fold-joint": ("A", "C", "B"), "fold-check": ("A", "C", "B"),
         "fold-retry": ("B",), "fold-a-joint": ("A",),
         "fold-b-joint": ("B",), "fold-c-joint": ("C",), "fold-smoke": ("A",),
         "fold-stress": ("interrupt", "timeout", "disconnect", "pause", "deadline")}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def close(a, b):
    return bool(np.allclose(a, b, atol=1e-7, rtol=0))


def verify_pads(trace, moves, slip):
    """Bind tool changes to authorised motion ticks, including the injected release."""
    expected = []
    for move in moves:
        cmd, step, leg = move["command"], move["steps"], move["leg"]
        if leg in ("grasp", "release"):
            sides = {"LEFT": (0,), "RIGHT": (1,), "FINISH": (0, 1)}[move["stage"]]
            tick, hand = (9, "close") if leg == "grasp" else (1, "open")
            if step >= tick:
                expected.extend((cmd, tick, side, hand, False) for side in sides)
        elif slip and leg == "lift" and move["stage"] == "LEFT":
            expected.append((cmd, step-23, 0, "open", True))
        elif leg == "retry" and step >= 29:
            expected.append((cmd, 29, 0, "close", False))
    actual = [r for r in trace if "pad" in r]
    check([(r["command"], r["step"], r["pad"]["side"], r["pad"]["command"], r["injected"])
           for r in actual] == expected, "pad sequence")
    ticks = {(r["command"], r["step"]):r for r in trace if "target" in r}
    lifted = [r for r in trace if "before_slip" in r]
    check(len(lifted) == int(slip), "missing or unexpected lift proof")
    for row in actual:
        pad = row["pad"]
        tick = ticks[row["command"], row["step"]]
        check(close(tick["sim_s"]-row["sim_s"], 1/60)
              and pad["constraint"] == (pad["command"] == "close"), "pad timing or attachment")
        if pad["constraint"]:
            check(0 <= pad["distance_m"] < .04 and len(set(pad["indices"])) == len(pad["indices"]) == 12
                  and all(0 <= i < 9844 for i in pad["indices"]), "invalid grasp region")
        if row["injected"]:
            proof, = lifted
            point = np.array(proof["before_slip"])
            check(proof["command"] == row["command"] and proof["sim_s"] == row["sim_s"]
                  and proof["pad_m"] == pad["centre_m"] and point[2] >= .12
                  and np.linalg.norm(point-proof["pad_m"]) <= .08, "not lifted before slip")


def verify_material(folder, trace, feedback, events, moves, profile):
    """Rebuild both pinches and every hold, including frames that authorised no order."""
    flat = np.load(folder/"flat.npy", allow_pickle=False)
    check(sane(flat) and digest(folder/"flat.npy") == profile["flat_sha256"], "flat mesh")
    landmark = landmarks(flat)[6]
    check(landmark == profile["reference"]["initial_m"][6], "cuff landmark")
    holds = [r["observation"] for r in feedback if r["event"] == "OBSERVATION"
             and r["observation"]["expected_hold"]]
    keys = [v["observation_id"] for v in holds]
    check(keys == [r["geometry"] for r in trace if "geometry" in r]
          and len(keys) == len(set(keys)), "missing, repeated or reordered contact")
    observations = {v["observation_id"]: v for v in holds}
    frames = {r["observation"]: r for r in trace if "observation" in r}
    commands = {m["command"]: m for m in moves}
    original, patches, recovery = None, {}, []
    pinches, samples = [], []
    slip = None

    def mesh(key, suffix=""):
        check(re.fullmatch("[a-f0-9]{32}", key), "invalid mesh id")
        values = np.load(folder/(key+suffix+".npy"), allow_pickle=False)
        check(sane(values), "invalid material mesh")
        return values

    for row in trace:
        if "pad" in row and row["pad"]["constraint"]:
            pad, cmd = row["pad"], row["command"]
            picked = pad["indices"]
            patches[pad["side"]] = picked
            check(cuff.indices(picked) and cuff.region(pad["positions_m"]), "bad pinch")
            if commands[cmd]["stage"] != "LEFT":
                continue
            x = mesh(cmd, "-close")
            distances = np.linalg.norm(x-pad["centre_m"], axis=1)
            check(picked == np.argsort(distances, kind="stable")[:cuff.COUNT].tolist()
                  and close(distances.min(), pad["distance_m"]) and pad["positions_m"] == x[picked].tolist(),
                  "pinch changed")
            if original is None:
                check(commands[cmd]["leg"] == "grasp", "missing first pinch")
                original = picked
            else:
                check(commands[cmd]["operation"] == "RECOVERY" and slip, "unrequested regrasp")
            check(pad["original_indices"] == original and pad["same_cuff"] is True
                  and cuff.same_cuff(flat[original].tolist(), flat[picked].tolist(), landmark), "foreign cuff")
            pinches.append(dict(command=cmd, sim_s=row["sim_s"], pad_m=pad["centre_m"],
                                indices=picked, flat_m=flat[picked].tolist(), positions_m=pad["positions_m"]))
        elif "before_slip" in row:
            pts = row["original_positions_m"]
            check(original and row["original_indices"] == original
                  and pts == mesh(row["command"], "-before-slip")[original].tolist()
                  and close(cuff.centre(pts), row["before_slip"])
                  and cuff.track(pts, pts, row["pad_m"], raised=True)[1], "wrong pre-slip material")
            slip = row
        elif "geometry" in row:
            key = row["geometry"]
            obs, frame = observations[key], frames[key]
            contacts = row["contacts"]
            sides = {"LEFT": [0], "RIGHT": [1], "FINISH": [0, 1]}[obs["stage"]]
            check([c["side"] for c in contacts] == sides and obs["phase"] == obs["stage"]+"_HOLD",
                  "hold sides or phase")
            for c in contacts:
                side = c["side"]
                picked = patches[side]
                first = original if obs["stage"] == "LEFT" else picked
                initial, actual = c["original_positions_m"], c["positions_m"]
                check(c["original_indices"] == first and c["indices"] == picked
                      and c["local"] is True, "material identity")
                if obs["stage"] == "LEFT":
                    x = mesh(key)
                    check(initial == x[first].tolist() and actual == x[picked].tolist(), "material displaced")
                    if frame["leg"] == "transfer":
                        samples.append(dict(observation=key, purpose=frame["purpose"], sim_s=obs["sim_time_s"],
                                            **c))
                        if frame["purpose"] == "VERIFY":
                            recovery.append(samples[-1])
                gap, follows = cuff.track(initial, actual, c["pad_m"], raised=frame["leg"] in ("transfer", "arc"))
                delta = np.abs(np.array(frame["q"][side][6:])-profile["baseline"][side][6:]).max()
                score = max(0., 1.-gap/.05) if delta >= .20 else 0.
                check(close(c["original_m"], cuff.centre(initial)) and close(c["patch_m"], cuff.centre(actual))
                      and close(c["gap_m"], gap) and close(c["delta_rad"], delta)
                      and close(score, c["score"]) and c["held"] is bool(follows and score >= .20),
                      "hold geometry")
            held = all(c["held"] for c in contacts)
            check(obs["hold"] == dict(status="HELD" if held else "NOT_HELD", source="geometry_diagnostic",
                                      observation_id=key, evidence_ref=key)
                  and obs["deviation_clear"] is held and obs["embedding"] == [min(c["score"] for c in contacts)],
                  "hold observation")
    verified = [e for e in events if e["event"] == "RECOVERY_VERIFIED"]
    if not verified:
        check(not recovery, "unverified regrasp")
        return None
    event, = verified
    retry, = [m for m in moves if m["operation"] == "RECOVERY"]
    done, = [e for e in events if e["event"] == "SEGMENT_FINISHED"
             and e["details"]["command_id"] == retry["command"]]
    check(len(pinches) == 2 and pinches[-1]["command"] == retry["command"] and slip
          and len(recovery) >= 3 and close(np.diff([r["sim_s"] for r in recovery[-3:]]), .1)
          and done["details"]["device_sim_s"] < recovery[0]["sim_s"]
          and all(r["held"] for r in recovery)
          and event["details"]["evidence"] == observations[recovery[-1]["observation"]]["hold"],
          "recovery proof")
    window = events[events.index(done)+1:events.index(event)]
    check([e["details"]["observation_id"] for e in window if e["event"] == "OBSERVATION"]
          == [r["observation"] for r in recovery] and not any(e["event"] == "ORDER_SENT" for e in window),
          "motion before verification")
    return dict(landmark_m=landmark, pinches=pinches, before_slip=slip,
                preflight=retry["observation_id"], verified=event["details"]["evidence"]["observation_id"],
                finish_sim_s=done["details"]["device_sim_s"], observations=samples)


def verify_settling(device, profile):
    trace = device["trace"]
    stops = {r["order"]["stop_request_id"]: r for r in device["stops"]}
    frames = {r["observation"]: r for r in trace if r.get("purpose") == "PREFLIGHT"}
    records = [r for r in trace if "settling" in r]
    check(profile.get("preflight_steps") == PREFLIGHT_STEPS
          and [r["settling"] for r in records] == list(frames), "cuff settling observations")
    for row in records:
        proof = row["proof"]
        stop = stops[proof]
        frame = frames[row["settling"]]
        rest = stop["rows"]
        extra = row["passive"]
        check(row["rest_steps"] == len(rest) and len(extra) == max(0, PREFLIGHT_STEPS-len(rest)),
              "cuff settling steps")
        last = rest[-1]
        channels = profile["caps"]["channels"]
        for sample in extra:
            measured = speeds(last, sample, profile["joint_names"])
            check(sample["targets_match"] and sample["step_fetched"]
                  and last["wall_s"] <= sample["begin_s"] <= sample["wall_s"]
                  and measured.keys() == channels.keys()
                  and all(abs(v) <= (.01 if channels[k] == "rad/s" else .005)
                          for k, v in measured.items()), "movement during passive settling")
            last = sample
        check(close(frame["sim_s"]-last["sim_s"], 1/60)
              and last["wall_s"] <= frame["camera_start"] <= rest[-1]["wall_s"]+1,
              "preflight clock")
        for r in trace:
            order = r.get("order", {})
            if order.get("observation_id") == frame["observation"]:
                check(order["operation"] == "RECOVERY" and order["proof_id"] == proof
                      and order["control_generation"] == stop["order"]["control_generation"], "rebound proof")


def verify_dispatches(profile, device, sent, moves, completed, proofs, messages, events, task, folder):
    trace = device["trace"]
    caps = profile["caps"]
    expected = np.array(profile["initial_targets"])
    stops = {row["order"]["control_generation"]: row for row in device["stops"]}
    by_command = {m["command"]: [] for m in moves}
    for row in trace:
        if "target" in row:
            check(row["command"] in by_command, "unbound target")
            by_command[row["command"]].append(row)
    leg_order = []
    for order, move in zip(sent, moves):
        oid, op = order["observation_id"], order["operation"]
        gen, cmd, when = move["generation"], move["command"], move["dispatch"]
        check(move["task"] == task and gen == order["control_generation"]
              and move["stage"] == order["stage"] and op == move["operation"], "motion identity")
        proof = proofs.pop(gen, None)
        if proof:
            check(order["proof_id"] == proof[0] and proof[1] <= when <= proof[1]+1-TIME_MARGIN_S,
                  "invalid or stale proof")
            brake = stops[gen]["brake"]["targets"]
            if brake:
                expected = np.array([brake["left"], brake["right"]])
        else:
            check(order["proof_id"] is None and op == "NORMAL", "reused stop proof")
        captured, = [r for r in trace if r.get("observation") == oid]
        obs, = [m["observation"] for m in messages if m["event"] == "OBSERVATION"
                and m["observation"]["observation_id"] == oid]
        finding, = [e["details"] for e in events if e["event"] == "FINDING"
                    and e["details"]["decision_id"] == order["decision_id"]]
        check(not observation_error(obs, caps, when) and not scene_error(obs, PROFILE)
              and not proposal_error(obs["proposal"], op, obs, caps, PROFILE)
              and "input_error" not in obs and obs["joint_ref"] == finding["observation_id"] == oid
              and all(order[k] == obs[k] for k in ("stage", "phase", "capture_wall_monotonic_s"))
              and all(order[k] == obs["proposal"][k] for k in ("proposal_ref", "duration_sim_s", "max_wall_s")),
              "observation or proposal mismatch")
        check(order["valid_until_wall_s"] == order["capture_wall_monotonic_s"]+1
              and captured["camera_start"] == order["capture_wall_monotonic_s"] <= when
              and when <= min(captured["camera_start"]+1, order["valid_until_wall_s"])-TIME_MARGIN_S
              and captured["camera"] == obs["camera_ref"] == oid+".png"
              and (folder/captured["camera"]).is_file(), "expired or missing camera")
        if obs["expected_hold"]:
            contacts, = [r["contacts"] for r in trace if r.get("geometry") == oid]
            sides = {"LEFT": [0], "RIGHT": [1], "FINISH": [0, 1]}[move["stage"]]
            check([r["side"] for r in contacts] == sides
                  and finding["raw_score"] == obs["embedding"][0] == min(r["score"] for r in contacts),
                  "contact score")
            check((op == "RECOVERY") == (obs["hold"]["status"] == "NOT_HELD")
                  == (not all(c["held"] for c in contacts))
                  == (finding["status"] == "ANOMALY") == (finding["raw_score"] < .20), "hold status")
        else:
            check(op == "NORMAL" and finding["status"] == "NORMAL", "unexpected recovery")
        check(op == "RECOVERY" or obs["deviation_clear"] is True, "unresolved deviation")
        ticks = by_command[cmd]
        planned = round(order["duration_sim_s"]*60)
        check(ticks and [r["step"] for r in ticks] == list(range(1, len(ticks)+1))
              and (len(ticks) == planned if cmd in completed else len(ticks) < planned)
              and when <= ticks[0]["wall_s"] <= ticks[-1]["wall_s"] <= when+order["max_wall_s"],
              "motion length or deadline")
        check(all(b["wall_s"] > a["wall_s"] and close(b["sim_s"]-a["sim_s"], 1/60)
                  for a, b in zip(ticks, ticks[1:])), "physics steps")
        check(all(r["received"] >= ticks[-1]["wall_s"] for r in trace if
                  r.get("order", {}).get("operation") == "HALT" and r["order"]["control_generation"] > gen),
              "movement after HALT")
        rows = np.array([r["target"] for r in ticks])
        check_path(expected, rows, np.array(profile["limits"]))
        expected = rows[-1]
        if op == "NORMAL":
            pair = move["stage"], move["leg"]
            if not leg_order or leg_order[-1] != pair:
                leg_order.append(pair)
        move.update(observation_id=oid, decision_id=order["decision_id"],
                    authorization_id=order["authorization_id"], steps=len(ticks))
    return leg_order


def same_score(data, measured, saved):
    """Keep exact comparison across the two workstation Python sum implementations."""
    if measured == saved:
        return True
    if measured.get("quality") not in ("PASS", "FAIL"):
        return False
    # The 3.10 simulator adds left to right. The newer Studio interpreter
    # uses compensated float summation. Reproduce both eight-point means
    # without relaxing any threshold, other metric or the recorded verdict.
    sequential = compensated = 0.
    for sample in data["samples"]:
        errors = [dist(a, b)/measured["w0_m"] for a, b in zip(sample["positions_m"], data["targets_m"])]
        total = 0.
        for error in errors:
            total += error
        sequential = max(sequential, total/len(errors))
        compensated = max(compensated, fsum(errors)/len(errors))
    return any(dict(measured, worst=dict(measured["worst"], mean=mean)) == saved
               for mean in (sequential, compensated))


class FinalSample(NamedTuple):
    task: str
    stop: str
    rest_sim_s: float
    last_sim_s: float


def verify_completion(folder, profile, ledger, device, feedback, moves, finished, legs):
    task, events, view = ledger["task"], ledger["events"], ledger["view"]
    result = view["result"]
    check(view["state"] == ledger["terminal"] == "COMPLETED" and view["stop"] == "CONFIRMED"
          and not view["allowed"] and not view["pending_stop"] and view["evaluation_eligible"] is False
          and result["terminal_reason"] == "DR03_AND_REST" and not result["manual"]
          and not result["help_requested"] and result["autonomous_success"] is not True, "terminal")
    completions = [e["details"] for e in events if e["event"] == "SEGMENT_FINISHED"]
    stages = [c["stage"] for c in completions if c["stage_complete"]]
    expected = [(leg.stage, leg.name) for leg in sequence()]
    check(legs == expected and stages == list(STAGES)
          and finished == [m["command"] for m in moves]
          and all(c["stage"] == m["stage"] and c["command_id"] == m["command"]
                  and (not c["stage_complete"] or m["leg"] == "clear") for c, m in zip(completions, moves)),
          "incomplete fold")
    clear = {m["command"] for m in moves if m["stage"] == "FINISH" and m["leg"] == "clear"}
    tail = [r["target"] for r in device["trace"] if "target" in r and r["command"] in clear]
    check(len(tail) > SETTLE_TICKS and all(q == tail[-1] for q in tail[-SETTLE_TICKS-1:]),
          "unstable final targets")
    for key in ("flat", "faces"):
        check(digest(folder/(key+".npy")) == profile[key+"_sha256"], "initial mesh changed")
    contour = Contour(np.load(folder/"flat.npy"), np.load(folder/"faces.npy"))
    check(json.loads(json.dumps(contour.ref)) == profile["reference"], "target changed")
    samples = [m["observation"] for m in feedback if m["event"] == "OBSERVATION"
               and m["observation"].get("goal_visible")][-11:]
    frames = [e["details"] for e in events if e["event"] == "OBSERVATION"][-11:]
    positions = {r["observation"]: r["q"] for r in device["trace"] if "observation" in r}
    times = [o["sim_time_s"] for o in samples]
    check(len(samples) == len(frames) == 11 and times[0] > completions[-1]["device_sim_s"]
          and close(np.diff(times), .1) and close(times[-1]-times[0], 1.), "goal window")
    for obs, frame in zip(samples, frames):
        oid = obs["observation_id"]
        check(frame["observation_id"] == oid and frame["released"] and frame["clear"]
              and frame["visible_goal"] and goal_matches(obs, stages, list(STAGES))
              and np.abs(np.array(positions[oid])[:, 6:]-np.array(profile["baseline"])[:, 6:]).max() < .20,
              "unconfirmed release")
        geometry = contour.compare(np.load(folder/(oid+".npy")))
        check(all(close(v, obs[k]) and v == frame[k] for k, v in geometry.items()), "goal mismatch")
    raw = (folder/"quality-input.json").read_bytes()
    data = json.loads(raw)
    rest = device["stops"][-1]
    check(task == data["task_id"] == device["task"]
          and rest["order"]["last_command_id"] == finished[-1]
          and rest["order"]["stop_request_id"] == data["stop_request_id"]
          and data["rest_sim_s"] == rest["rows"][-1]["sim_s"] and data["rest_sim_s"] >= times[-1],
          "final proof")
    times = [r["sim_s"] for r in data["samples"]]
    check(len(times) == SAMPLE_COUNT and close(times[0]-data["rest_sim_s"], 1/60)
          and close(np.diff(times), STRIDE/60), "quality sampling")
    meshes = np.load(folder/"endpoint.npy")
    check(meshes.shape == (SAMPLE_COUNT, 9844, 3) and np.isfinite(meshes).all(), "endpoint mesh")
    rebuilt = endpoint(task, rest["order"]["stop_request_id"], data["rest_sim_s"],
                       ["left", "right", "hem"], contour.ref, times, meshes)
    check(json.loads(json.dumps(rebuilt)) == data, "landmarks changed")
    review, measured = bind_evaluation(raw, ledger, profile["reference"])
    saved = load(folder/"quality.json")
    evaluation, = [e for e in events if e["event"] == "EVALUATION"]
    check(all(evaluation["details"][k] == v for k, v in review.items())
          and result["quality"] == measured["quality"] and result["quality_reason"] == review["reason"]
          and measured["quality"] in ("PASS", "FAIL") and same_score(data, measured, saved),
          "evaluation mismatch")
    metrics = dict(worst=saved["worst"], reasons=measured["reasons"],
                   thickness_mm=data["thickness_mm"], hem_skew_mm=data["hem_skew_mm"],
                   iou=min(o["iou"] for o in samples),
                   centroid_error_w0=max(o["centroid_error_w0"] for o in samples))
    # Only a verified device stop and the reconstructed sample series can
    # authorize the start time of a matching downstream stroke.
    return metrics, FinalSample(task, rest["order"]["stop_request_id"], data["rest_sim_s"], times[-1])


def verify_gap(folder, task, gap, frames):
    """Only the isolated A driver may interrupt the camera endpoint."""
    before, frozen, after = [gap[k] for k in ("before", "frozen", "after")]
    check(folder.name == "A" and gap["task"] == task and gap["intents"] == 1
          and all(s["task"] == s["id"] == task and s["visible"] and s["controls"]
                  and not s["otherVideo"] and s["state"] == "RUNNING"
                  for s in (before, frozen, after)), "wrong task during stream interruption")
    check(before["live"] and not frozen["live"] and after["live"]
          and "画面暂未更新" in frozen["text"] and before["at"] < frozen["at"] < after["at"]
          and 0 < before["frame"] == frozen["frame"] < after["frame"] <= len(frames)
          and before["sha256"] == frozen["sha256"] != after["sha256"]
          and re.fullmatch("[a-f0-9]{64}", before["sha256"])
          and re.fullmatch("[a-f0-9]{64}", after["sha256"]), "freeze or recovery")
    dropped = gap["dropped"]
    check(dropped and all(
        d["task"] == task and type(d["frame"]) is int and before["frame"] < d["frame"] <= after["frame"]
        and d["sha256"] == digest(frames[d["frame"]-1]) for d in dropped),
        "no matching live frames withheld")
    # Polling while frozen can request the same JPEG more than once.
    return dict(frozen_frame=frozen["frame"], resumed_frame=after["frame"],
                withheld=len(dropped), unique_frames=len({d["frame"] for d in dropped}),
                frozen_at_ms=frozen["at"], resumed_at_ms=after["at"])


def verify_continuity(shared, dock, expected):
    """Only the offline experiment may reproduce a specific registered failure."""
    maximum, point, axis = max(
        (abs(a - b) * 1000, point, axis)
        for point, (start, end) in enumerate(zip(shared["landmarks_m"], dock["landmarks_m"], strict=True), 1)
        for axis, a, b in zip("XYZ", start, end, strict=True))
    reason = "garment changed between handoff and docking"
    if expected is None:
        check(maximum <= 3, reason)
        return None
    check(maximum > 3, "recorded handoff failure not reproduced")
    failure = dict(reason=reason, limit_mm=3, maximum_mm=maximum, landmark=point, axis=axis,
                   shared_end=shared["step"], dock_start=dock["step"])
    check(failure == expected, "handoff evidence")
    return failure


def verify_transfer(folder, profile, task, view, frames, moves, *, final=None, batch_item=None,
                    expect_drift=False, expected_handoff=None):
    """Bind transport frames and measured cloth to the same station trial."""
    inbound = load(folder/"infeed.json")
    check(inbound["trial"] == profile["trial_id"] and view["task_id"] == task, "arrival identity")
    # Older, single-garment profiles have no manifest. For a batch, require
    # the independently selected entry even if the item was never released.
    if batch_item is not None or any(k in profile for k in ("batch_sha256", "batch_size", "piece")):
        check(batch_item is not None and batch_item["piece"] == profile.get("piece")
              and batch_item["mesh"] == profile.get("mesh") == inbound["mesh"], "batch mesh")
    elif "mesh" in profile:
        check(inbound["mesh"] == profile["mesh"], "arrival mesh")
    fast = profile.get("fast_line") is True
    dock_only = profile.get("dock_only") is True
    check(expected_handoff is None or (batch_item and dock_only and not expect_drift
          and view["state"] == "COMPLETED" and view["result"]["quality"] == "PASS"), "unexpected gap")
    dock = conveyor.validate_stroke(inbound["rows"], False, fast=fast, dock_only=dock_only)
    expected = (len(inbound["rows"])-1) // conveyor.STRIDE + 1
    intro = sorted((folder/"media"/"infeed").glob("????.jpg"))
    check(len(intro) == expected and all(
        p.name == f"{i:04d}.jpg" and p.stat().st_size > 0
        and inbound["rows"][i*conveyor.STRIDE]["frame"] == i for i,p in enumerate(intro)), "arrival frames")
    check(np.allclose(inbound["rows"][-1]["landmarks_m"], profile["reference"]["initial_m"],
                      rtol=0, atol=.003), "arrival mismatch")
    proof = dict(infeed=dock, intro_frames=expected if moves else 0)
    shared = sorted((folder/"media/handoff").glob("????.jpg"))
    if dock_only:
        arrival = load(folder/"handoff.json")
        check(profile.get("coupled") and arrival["piece"] == profile["piece"] > 1
              and arrival["mesh"] == inbound["mesh"] and arrival["trial"] == inbound["trial"]
              and arrival["rows"][-1]["step"] == profile["previous_step"]
              and arrival["rows"][-1]["sim_s"] < inbound["rows"][0]["sim_s"], "shared arrival identity")
        proof["shared"] = conveyor.validate_stroke(arrival["rows"], False, queued=True)
        failure = verify_continuity(arrival["rows"][-1], inbound["rows"][0], expected_handoff)
        if failure is not None:
            proof["handoff_failure"] = failure
        check(len(shared) == conveyor.END//conveyor.STRIDE+1 and all(
            f.name == f"{i:04d}.jpg" and f.stat().st_size > 0 for i, f in enumerate(shared)), "shared frames")
        if moves:
            proof["intro_frames"] += len(shared)
    else:
        check(not shared and not (folder/"handoff.json").exists(), "unexpected shared arrival")
    released = folder/"released"
    outgoing = [p for p in frames if p.name.endswith("-outfeed.jpg")]
    if view["state"] != "COMPLETED" or view["result"]["quality"] != "PASS":
        check(not any(p.exists() for p in (released, folder/"release.json", folder/"outfeed.json"))
              and not outgoing, "unexpected transfer")
        return proof
    end = load(folder/"outfeed.json")
    last = load(folder/"sampling.json")
    check(final is not None and view["stop"] == "CONFIRMED" and not view["pending_stop"] and moves
          and end["trial"] == inbound["trial"] and end["mesh"] == inbound["mesh"]
          and task == final.task == last["task_id"] == end["task"]
          and final.stop == end["stop"] == last["stop_request_id"]
          and final.rest_sim_s == last["rest_sim_s"]
          and load(folder/"release.json") == dict(task=task, stop=final.stop), "release identity")
    failed = folder/"delivery-failed"
    if expect_drift:
        check(batch_item and not released.exists()
              and failed.read_text(encoding="ascii") == (folder/"removed").read_text(encoding="ascii") == task
              and load(folder/"item.json")["row"]["transfer"] == "BLOCKED", "blocked receipt")
    else:
        check(not failed.exists() and released.read_text(encoding="ascii") == task, "release identity")
    # Tick zero records the stationary stack. Equality with the final
    # sample is expected. The first moving tick must be later.
    check(end["rows"] and final.rest_sim_s < final.last_sim_s <= end["rows"][0]["sim_s"],
          "departure before final sample")
    fast_out = profile.get("fast_outfeed", fast) is True  # legacy trials used matching strokes
    expected = (conveyor.FAST_END if fast_out else conveyor.END) // conveyor.STRIDE + 1
    check(len(outgoing) == expected and frames[-expected:] == outgoing and all(
        int(f.name[:8]) == end["rows"][i*conveyor.STRIDE]["frame"]
        for i,f in enumerate(outgoing)), "departure frames")
    check(end["rows"][0]["step"] > inbound["rows"][-1]["step"] and np.allclose(
        end["rows"][0]["landmarks_m"], landmarks(np.load(folder/"endpoint.npy")[-1]),
        rtol=0, atol=1e-6), "departure mismatch")
    try:
        stroke = conveyor.validate_stroke(
            end["rows"], True, fast=fast_out, steady=profile.get("steady_outfeed") is True)
    except ValueError as exc:
        if not expect_drift or str(exc) != "CARRIER_DRIFT":
            raise
        # The next pallet can have arrived even though this garment was not delivered.
        cloth = np.asarray([r["landmarks_m"] for r in end["rows"]])[:, :, :2]
        tray = np.asarray([r["carrier_m"] for r in end["rows"]])[:, :2]
        slip = np.linalg.norm(cloth - cloth[0] - (tray - tray[0])[:, None, :], axis=2)
        proof["blocked_slip_m"] = float(slip.max())
    else:
        check(not expect_drift, "expected rejected outfeed")
        proof["outfeed"] = stroke
    return proof


def verify_execution(folder, profile, ledger, device, *, batch_item=None, expect_drift=False,
                     expected_handoff=None):
    """Rebuild the device, ledger and media evidence independently of the UI driver."""
    name = folder.name
    transport = load(folder/"transport.json")
    task, events, view = ledger["task"], ledger["events"], ledger["view"]
    expected_seed = PROFILE.seed
    if "placement_group" in profile:
        from .batch_line import plan_digest, placement
        expected_seed, xy = placement(profile["placement_group"], profile["piece"])
        check(batch_item and profile["plan_sha256"] == plan_digest(profile["placement_group"])
              and profile["placement_seed"] == expected_seed and profile["placement_xy_m"] == xy
              and all(profile[k] == v for k, v in batch_item.items()), "seed and placement")
    caps = profile["caps"]
    check(caps == capabilities(caps["device_session"])
          and capability_id(caps) == profile["capabilities_sha256"] == CAPABILITIES_SHA256
          and profile["joint_names"] == [JOINTS, JOINTS] and profile["pid"] != transport["pid"]
          and profile["trial_id"] == device["trial"] and profile["seed"] == expected_seed,
          "unexpected rig")
    check(task == device["task"] == view["task_id"]
          and all(e["details"]["capabilities"] == caps for e in events if e["event"] == "VALIDATION_ACCEPTED"),
          "run identity")
    _, _, stops, proofs, sent, _, _, moves, finished, feedback = check_transport(
        name, profile, device, transport, events, task)
    verify_settling(device, profile)
    timings = verify_frames(device["trace"], feedback, events, {p.name for p in folder.glob("*.png")})
    check(profile.get("minimum_rest_steps") == REST_STEPS
          and all(len(s["rows"]) >= REST_STEPS for s in device["stops"]), "rest sample floor")
    legs = verify_dispatches(profile, device, sent, moves, finished, proofs, feedback,
                             events, task, folder)
    check(profile["early_open"] == (name in ("B", "interrupt")), "wrong fault setting")
    verify_pads(device["trace"], moves, profile["early_open"])
    material = verify_material(folder, device["trace"], feedback, events, moves, profile)
    check((material is not None) == (name == "B"), "unexpected cuff proof")
    recovery = [m for m in moves if m["operation"] == "RECOVERY"]
    injected = [r for r in device["trace"] if r.get("injected")]
    check(view["attempts"] == len(recovery) == len(injected) == int(name in ("B", "interrupt")),
          "injection or retry count")
    if recovery:
        check(injected[0]["pad"]["command"] == "open" and injected[0]["pad"]["side"] == 0
              and recovery[0]["leg"] == "retry" and recovery[0]["stage"] == "LEFT"
              and any(s["last"] == injected[0]["command"] and s["generation"] == recovery[0]["generation"]
                      for s in stops), "slip preflight")
    metrics = final = None
    if name in ("A", "B", "pause", "line"):
        metrics, final = verify_completion(folder, profile, ledger, device, feedback, moves, finished, legs)
        if name == "B":
            verified, = [r for r in events if r["event"] == "RECOVERY_VERIFIED"]
            check(view["result"]["local_recovery"] == "HELD" and verified["details"]["evidence"]["status"]
                  == "HELD" and recovery[0]["steps"] <= 60, "retry verification")
        if name == "pause":
            names = [e["event"] for e in events]
            check(names.index("UI_SESSION_LOST") < names.index("UI_REBOUND")
                  < names.index("VALIDATION_ACCEPTED", names.index("UI_REBOUND")) < names.index("ORDER_SENT"),
                  "automatic resume")
    else:
        check(not (folder/"quality.json").exists(), "stale grade")
        if name == "C":
            check(not moves and any(m.get("observation", {}).get("input_error") == "MISSING_SENSOR"
                                     for m in feedback), "C moved")
        elif name == "interrupt":
            check(view["state"] == "TERMINATED" and view["stop"] == "CONFIRMED"
                  and view["result"]["local_recovery"] == "UNCONFIRMED"
                  and stops[-1]["interrupted"] == recovery[0]["command"] and moves[-1] == recovery[0]
                  and recovery[0]["command"] not in finished, "interruption")
        elif name == "timeout":
            check(not moves and view["state"] == "FAILED" and view["reason_code"] == "REST_TIMEOUT"
                  and view["stop"] == "UNCONFIRMED", "timeout")
        elif name == "deadline":
            timed = [e["details"] for e in events if e["event"] == "DECISION_TIMEOUT"]
            check(legs == [("LEFT", name) for name in ("approach", "grasp", "lift")]
                  and len(timed) == 3 and all(d["worker_exit_confirmed"] and d["worker_exit_s"] <= 2.
                                             for d in timed)
                  and view["stop"] == "CONFIRMED", "hard scorer deadline")
        elif name == "disconnect":
            check(len(moves) == 1 and not finished and moves[0]["steps"] == 30 and view["state"] == "FAILED"
                  and view["stop"] == "CONFIRMED" and view["reason_code"] == "ADAPTER_DISCONNECTED"
                  and any(e["event"] == "HALT_REQUESTED" and e["details"]["reason"] == "EXPLICIT_DEVICE_RECHECK"
                          for e in events), "disconnect")
    check_motion(dict(case=name, task=task, commands=len(moves), steps=sum(m["steps"] for m in moves),
                      recovery_commands=len(recovery), local_recovery=view["result"]["local_recovery"],
                      moves=moves, rest=stops, state=view["state"], cuff=material))
    media = folder/"media"/task
    frames = sorted(media.glob("????????-*.jpg"))
    check(frames and all(f.name.startswith(f"{n:08d}-") for n, f in enumerate(frames, 1))
          and bool(moves) == any("-motion" in f.name for f in frames), "camera capture")
    clip = media/"replay.mp4"
    check(clip.is_file() and clip.stat().st_size > 0, "missing replay")
    proof = dict(scores=timings, metrics=metrics, cuff=material, moves=moves, stops=stops,
                 video_sha256=digest(clip))
    if profile.get("station") == "line":
        proof["transfer"] = verify_transfer(folder, profile, task, view, frames, moves,
                                            final=final, batch_item=batch_item, expect_drift=expect_drift,
                                            expected_handoff=expected_handoff)
    proof["frames"] = len(frames) + proof.get("transfer", {}).get("intro_frames", 0)
    return proof, frames, final


def verify_case(folder, joint=False, *, station=None, gap=False):
    name = folder.name
    profile, device, browser = [load(folder/(f+".json")) for f in ("profile", "device", "browser")]
    check(profile.get("station") == station, "mixed station")
    check(("gap" in browser) == gap, "camera test mode")
    ledger = read_ledger(folder)
    task, events, view = ledger["task"], ledger["events"], ledger["view"]
    check(browser["name"] == name and (browser.get("driver") == "observer") == joint
          and (not joint or browser["replay"]["returned"] is True)
          and task == browser["replay"]["task_id"] and browser["replay"]["read_only"], "browser run")
    success_path = name in ("A", "B", "pause")
    requests = check_requests(name, browser, ledger, task, completes=success_path)
    evidence, frames, _ = verify_execution(folder, profile, ledger, device)
    if success_path:
        for terminal in (browser["views"][-1], browser["last"]):
            check(all(terminal[k] == view[k] for k in ("task_id", "request_id", "sequence_no", "stage",
                  "attempts", "control_generation", "state", "stop", "result", "reason_code", "source",
                  "pending_stop", "authority", "allowed", "method")), "browser terminal")
        check(browser["last"]["fold_metrics"] == evidence["metrics"], "browser metrics")
    else:
        check_terminal_views(browser, ledger, task)
        check("fold_metrics" not in browser["last"], "stale grade")
        if name == "C":
            check_joint_assistance(name, browser, events, task, requests[0])
        if name == "deadline":
            check(any(v["reason_code"] == "THREE_UNUSABLE" for v in browser["views"]), "deadline view")
    count = evidence["frames"]
    if not joint:
        video = browser["video"]
        check(video["download"] == "Isaac-"+task+".mp4" and video["width"] == 640 and video["height"] == 480
              and close(video["duration"], (count+20)/10), "browser video")
    if gap:
        evidence["gap"] = verify_gap(folder, task, browser["gap"], frames)
    return dict(**evidence, case=name, task=task, trial=device["trial"], session=profile["caps"]["device_session"],
                request=requests[0],
                request_ids=requests, source_sha256=profile["source_sha256"], commit=profile["commit"],
                state=view["state"], stop=view["stop"], quality=view["result"]["quality"],
                recovery=view["result"]["local_recovery"], replay_events=browser["replay"]["count"],
                files={f.relative_to(folder).as_posix(): digest(f) for f in sorted(folder.rglob("*"))
                       if f.suffix in (".json", ".npy", ".png", ".sqlite3", ".mp4", ".jpg")})


def verify(root, revision=None):
    launch = load(root/"launch.json")
    names = NAMES[launch["batch"]]
    check((root/"complete.json").is_file() and (not revision or launch["commit"] == revision)
          and {d.name for d in root.iterdir() if d.is_dir()} == set(names), "incomplete batch")
    station, gap = launch.get("station"), launch.get("camera_gap", False)
    # Historical batches predate the optional scene switch.
    check(station in (None, "original", "static", "line"), "unknown station")
    check(type(gap) is bool and (not gap or launch["batch"] == "fold-smoke"), "camera test batch")
    rows = [verify_case(root/name, launch["batch"].endswith("-joint"), station=station, gap=gap)
            for name in names]
    inventory = SOURCES + EXTRA_FILES + ((conveyor.SOURCE,) if station in ("static", "line") else ())
    check_ids(rows, revision, inventory=inventory)
    check(all(row["commit"] == launch["commit"] for row in rows), "launch revision")
    rig = load(root/"profile.json")
    check(rig.get("station") == launch.get("station"), "workstation scene")
    sources = rows[0]["source_sha256"]
    check(rig["source"] == "simulation" and rig["vertices"] == 9844 and rig["joints"] == [JOINTS, JOINTS]
          and rig["target_source"] == "fold_motion.py table m"
          and rig["model"] == MODEL and rig["material"] == dict(MATERIAL, solver_position_iteration_count=16)
          and rig["pick_m"] == list(PICK) and close(rig["physics_dt_s"], 1/60)
          and rig["script_sha256"] == sources["tools/simulation/a3/workstation.py"]
          and rig["pad_sha256"] == sources["tools/simulation/a3/pads.py"], "workstation profile")
    return dict(scope="isolated TCLC_018 whole garment", launch=launch, rows=rows,
                root_sha256={k:digest(root/k) for k in ("profile.json", "complete.json", "launch.json")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.root, args.revision)
    with args.out.open("x", encoding="utf8") as output:
        json.dump(report, output, allow_nan=False, indent=2)
    for row in report["rows"]:
        print(row["case"], row["state"], row["stop"], row["quality"], row["frames"])
