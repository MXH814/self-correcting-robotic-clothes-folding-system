"""Reconcile web-check or observed web-joint runs without issuing a command."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from math import dist
from pathlib import Path
import re
import sqlite3
import subprocess

from a3.adapter.ipc import bounds, proof_time
from a3.adapter.sleeve import CAPABILITIES_SHA256, JOINTS, TIME_MARGIN_S, capabilities
from a3.core.assembly import capability_id
from a3.core.detectors import number
from a3.core.guards import rest_error, text_id
from .verify_frames import verify_frames
from .verify_rest import check, load, speeds


ROOT = Path(__file__).resolve().parents[3]
SOURCES = (
    "a3/adapter/rest.py", "tools/simulation/a3/rest_scene.py", "a3/core/guards.py",
    "a3/core/runtime.py", "tools/simulation/a3/workstation.py", "a3/adapter/sleeve.py",
    "a3/core/engine.py", "a3/core/assembly.py", "tools/simulation/a3/live_scene.py",
    "tools/simulation/a3/live_web.py", "tests/a3_adapter/stalled_scorer.py",
    "tests/a3_adapter/live_browser.cjs", "prototypes/a3/app.js",
)
# These predate per-case commit recording. Pin their complete source maps so
# published evidence can also be checked from a source ZIP without Git history.
LEGACY = {
    "fc619e17282f638d59029caf12115db7b0c9c7f4": "78da1d9e37b475618e30709c5f0183e5a7a0622e8cea9c8c3c4bdb3c6a153bc8",
    "1ad878d8eea573e05612b39270d22fa06ff2a264": "298bb4a606029eb14fa038d2850489a73d2b3a6c990bda25ff9b27ca09aa2089",
    "52b8649c77ceadad9289c22ba4690a6850188dd9": "298bb4a606029eb14fa038d2850489a73d2b3a6c990bda25ff9b27ca09aa2089",
    "c350396233158391ab0d7e24036bca8c87853295": "ae4b7d85824830c60f3fe7de4cf6da2349d8e46cc4619353f1f6485d94dd7983",
    "0694d532d739e2ad909b850b7a822565328f5291": "ae4b7d85824830c60f3fe7de4cf6da2349d8e46cc4619353f1f6485d94dd7983",
}


@lru_cache(maxsize=8)
def revision_sources(commit, sources=SOURCES):
    # Never resolve paths or revision expressions supplied by the record.
    check(isinstance(commit, str) and re.fullmatch("[0-9a-f]{40}", commit), "invalid commit")
    result = {}
    for path in sources:
        try:
            blob = subprocess.check_output(["git", "cat-file", "blob", commit+"^{commit}:"+path],
                                           cwd=ROOT, stderr=subprocess.PIPE)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError("missing source revision "+commit+" for "+path) from exc
        # The Windows checkout may use CRLF while Git stores LF.
        lf = blob.replace(b"\r\n", b"\n")
        result[path] = {sha256(raw).hexdigest() for raw in (lf, lf.replace(b"\n", b"\r\n"))}
    return result


def verify_stop(record, message, now, names, err):
    order = record["order"]
    samples = message["samples"]
    rows = record["rows"][-len(samples)-1:]
    check(len(rows)==len(samples)+1 and proof_time(samples,order,now,err), "window")
    check(all(r["usable"] and r["begin_s"] >= order["accepted_at"]
              and 0 <= r["wall_s"]-r["begin_s"] <= .020000001 for r in rows), "step duration")
    for a,b,s in zip(rows,rows[1:],samples):
        check(b["wall_s"]==s["wall_s"] and b["step_fetched"] and b["targets_match"]
              and b["barrier"] and not b["queue_depth"] and b["active"] is None
              and b["last_command_id"]==message["last_command_id"], "raw step")
        values = speeds(a,b,names)
        check(len(values)==68 and all(abs(v-s["velocities"][k])<1e-10 for k,v in values.items()),
              "measured speed")
    return dict(samples=len(samples), span_ms=round(1000*(samples[-1]["wall_s"]-samples[0]["wall_s"]),3),
                max_gap_ms=round(1000*max(b["wall_s"]-a["wall_s"] for a,b in zip(samples,samples[1:])),3),
                confirmed_ms=round(1000*(now-order["accepted_at"]),3))


def read_ledger(folder):
    db=sqlite3.connect((folder/"events.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)
    try:
        events=[json.loads(row) for row, in db.execute("SELECT body FROM events ORDER BY cursor")]
        (task_id,terminal,view),=db.execute("SELECT task,terminal,view FROM tasks")
    finally:
        db.close()
    return dict(events=events, task=task_id, terminal=terminal, view=json.loads(view))


def verify_case(folder, joint=False):
    data = {k:load(folder/(k+".json")) for k in ("profile","device","transport","browser")}
    photos = {f.name for f in folder.glob("*.png") if f.is_file()}
    result = verify_records(folder.name, **data, ledger=read_ledger(folder), photos=photos, joint=joint)
    result["files"] = {f.name:sha256(f.read_bytes()).hexdigest() for f in sorted(folder.iterdir())
                       if f.suffix in {".json",".sqlite3",".png"}}
    return result


def check_requests(name, browser, ledger, task, *, completes=False):
    """Bind the browser's actions to accepted requests and the terminal stop."""
    check(text_id(task), "invalid task")
    intents = browser.get("intents", [])
    actions = ["START"]
    if name == "pause":
        actions += ["PAUSE", "RESUME"]
    if not completes and name not in ("timeout", "disconnect"):
        actions.append("TERMINATE")
    check([i.get("action") for i in intents] == actions, "browser actions")
    requests = [i.get("request_id") for i in intents]
    check(all(map(text_id, requests)) and len(set(requests)) == len(requests), "request identity")
    check(intents[0].get("task_id") is None and all(i.get("task_id") == task for i in intents[1:]),
          "intent task")

    events = ledger["events"]
    # Initialization events have no task. Within the task the sequence must
    # be continuous, even if a replay count was edited along with the log.
    task_events = [e for e in events if e.get("task_id") is not None]
    count = len(task_events)
    check(count and browser["replay"].get("count") == count
          and all(e.get("task_id") == task and e.get("sequence_no") == i
                  for i, e in enumerate(task_events, 1)), "task replay sequence")
    check(browser["last"]["sequence_no"] == count, "terminal sequence")
    accepted = [e for e in events if e["event"] in ("VALIDATION_ACCEPTED", "INTENT_ACCEPTED")]
    check(len(accepted) == len(intents), "accepted request count")
    for intent, event in zip(intents, accepted):
        validation = intent["action"] in ("START", "RESUME")
        check(event["event"] == ("VALIDATION_ACCEPTED" if validation else "INTENT_ACCEPTED")
              and event.get("details", {}).get("origin" if validation else "action") == intent["action"]
              and event.get("task_id") == task and event.get("request_id") == intent["request_id"],
              "accepted request identity")

    halts = [e for e in events if e["event"] == "HALT_REQUESTED"]
    terminal = [e for e in halts if e.get("details", {}).get("reason") == "TERMINATED"]
    if actions[-1] != "TERMINATE":
        check(not terminal, "unexpected termination")
        return requests
    check(len(terminal) == 1 and terminal[0] is halts[-1], "termination HALT count")
    halt = terminal[0]
    request = requests[-1]
    order = halt["details"].get("order", {})
    check(order.get("operation") == "HALT" and text_id(order.get("command_id"))
          and text_id(order.get("stop_request_id")) and "control_generation" in order,
          "termination order")
    generation = order["control_generation"]
    # During recovery Runtime.preempt_motion fences the device before updating
    # the task's current request. The trigger always identifies the new intent.
    preempted = name == "interrupt" and halt.get("state") == "RECOVERING"
    check(halt.get("task_id") == order.get("task_id") == task
          and halt["details"].get("trigger_request_id") == request
          and sum(h.get("details", {}).get("trigger_request_id") == request for h in halts) == 1
          and halt.get("control_generation") == generation
          and halt.get("request_id") == (requests[-2] if preempted else request)
          and (preempted or halt.get("state") == "TERMINATED")
          and events.index(accepted[-2]) < events.index(halt) < events.index(accepted[-1]),
          "termination HALT identity")
    # A late message from an obsolete generation can appear between these events.
    tail = events[events.index(halt)+1:]
    receipts = [e for e in tail if e["event"] in ("HALT_ACK", "REST_CONFIRMED")]
    check([e["event"] for e in receipts] == ["HALT_ACK", "REST_CONFIRMED"]
          and tail.index(accepted[-1]) < tail.index(receipts[0])
          and receipts[0]["details"].get("command_id") == order["command_id"]
          and receipts[1]["details"].get("evidence", {}).get("stop_request_id") == order["stop_request_id"],
          "termination stop receipts")
    check(all(
        v.get("task_id") == task and v.get("request_id") == request
        and v.get("control_generation") == generation and v.get("state") == "TERMINATED"
        and v.get("reason_code") == "USER_TERMINATED"
        for v in (accepted[-1], *receipts, browser["last"])),
        "terminal request identity")
    check(receipts[1].get("stop") == browser["last"]["stop"] == "CONFIRMED", "terminal stop")
    return requests


def check_terminal_views(browser, ledger, task):
    """Compare the final frame, current browser view and persisted task independently."""
    check(browser.get("views"), "missing terminal frame")
    views = (browser["views"][-1], browser.get("last"), ledger.get("view"))
    fields = ("task_id", "request_id", "control_generation", "sequence_no", "attempts",
              "state", "stop", "reason_code", "authority", "allowed", "pending_stop", "result")
    result_fields = {"outcome", "terminal_reason", "local_recovery", "help_requested",
                     "manual", "quality", "quality_reason", "autonomous_success"}
    for view in views:
        check(isinstance(view, dict) and view.get("source") == "simulation"
              and view.get("evaluation_eligible") is False, "terminal source or eligibility")
        check(all(view.get(k) == views[0].get(k) for k in ("help_reason", "help_observation_id"))
              and all(k in view and view[k] == views[0][k] for k in fields)
              and view["task_id"] == task and view["state"] == ledger.get("terminal")
              and type(view["control_generation"]) is int and type(view["sequence_no"]) is int
              and type(view["attempts"]) is int,
              "terminal view mismatch")
        result = view["result"]
        # Dict equality alone treats 0 and False as equal.
        check(isinstance(result, dict) and result.keys() == result_fields
              and result["outcome"] == view["state"] and result["terminal_reason"] == view["reason_code"]
              and result["quality"] == "NOT_ASSESSED" and result["quality_reason"] == "NO_REVIEW"
              and type(result["help_requested"]) is bool and result["manual"] is False
              and result["autonomous_success"] is False, "terminal result")
    # Three matching summaries can still contradict the event history. A stop
    # timeout after asking for help counts, even if rest was never confirmed.
    asked = any(e.get("task_id") == task and e.get("event") == "HALT_REQUESTED"
                and e.get("state") == "WAITING_ASSISTANCE" for e in ledger["events"])
    check(views[0]["result"]["help_requested"] is asked, "terminal assistance")


def legacy_camera(profile):
    # The pre-commit archives are pinned by LEGACY. The other four published
    # revisions used encoder time. Never present these as camera-timing proofs.
    return profile.get("commit") in (
        None, "bf176871c2dfb622d9dc071a2c4697bcc4e321cd", "66151f23330bb4c40be9beebc7828d160f9e78f4",
        "b6ec7f535e1a756b5c4182f9305a9be06dbc5c81", "f7de19c67d396910878e83020e3e807102acbd3a")


def check_joint_assistance(name, browser, events, task, start, *, legacy=False):
    """Tie each observed waiting frame to its stop, before the operator terminates."""
    waiting = [v for v in browser["views"] if v.get("state") == "WAITING_ASSISTANCE"
               and v.get("stop") == "CONFIRMED"]
    task_events = {e["sequence_no"]: e for e in events if e.get("task_id") == task}
    confirmed = [e for e in task_events.values() if e["event"] == "REST_CONFIRMED"
                 and e["state"] == "WAITING_ASSISTANCE"]
    check(waiting and len(confirmed) == 1, "joint assistance")
    rest = confirmed[0]
    end = max(i for i, e in task_events.items() if e["event"] == "HALT_REQUESTED")
    missing = "MODEL_OR_CALIBRATION_UNAVAILABLE" if legacy else "GRASP_SENSOR_UNAVAILABLE"
    reason = missing if name == "C" else "SLEEVE_ONLY"
    fields = ("task_id", "request_id", "control_generation", "state", "stop", "reason_code", "source")
    if name == "C" and not legacy:
        obs, = [e["details"] for e in events if e["event"] == "OBSERVATION"]
        check(obs["input_error"] == "MISSING_SENSOR" and obs["input_reason"] == reason and
              all(v.get("help_reason") == reason and v.get("help_observation_id") == obs["observation_id"]
                  for v in [*waiting, browser["last"]]), "missing sensor reason")
    for view in waiting:
        # The browser may observe the same frame twice, or see later events
        # while still waiting. Never bind a stale or post-termination frame.
        seq = view.get("sequence_no")
        check(type(seq) is int and rest["sequence_no"] <= seq < end
              and type(view.get("control_generation")) is int
              and view.get("reason_code") == reason and view.get("request_id") == start
              and view.get("source") == "simulation" and view.get("evaluation_eligible") is False
              and all(view.get(k) == rest.get(k) == task_events[seq].get(k) for k in fields),
              "joint assistance frame")
        result = view.get("result")
        check(isinstance(result, dict) and result.get("help_requested") is True
              and result.get("quality") == "NOT_ASSESSED" and result.get("quality_reason") == "NO_REVIEW"
              and result.get("manual") is False and result.get("autonomous_success") is False
              and "local_recovery" in result and result["local_recovery"] == ("HELD" if name == "B" else None)
              and result["local_recovery"] == browser["last"]["result"]["local_recovery"]
              and type(view.get("attempts")) is int
              and view["attempts"] == browser["last"]["attempts"] == (1 if name == "B" else 0),
              "joint assistance result")


def verify_stops(name, trace, device, events, profile, err):
    """Consume the ordered HALT exchanges once, including startup and rechecks."""
    # A disconnect logs a local HALT that never crossed the pipe. Its explicit
    # recheck does cross it and must have an independent ACK and stop proof.
    wire = (r for r in trace if r.get("order", {}).get("operation") == "HALT"
            or r.get("message", {}).get("event") in ("HALT_ACK", "REST_SAMPLES"))
    ledger = (e for e in events if e["event"] in ("HALT_ACK", "REST_CONFIRMED", "REST_TIMEOUT")
              or (e["event"] == "HALT_REQUESTED" and e["details"]["reason"] != "ADAPTER_DISCONNECTED"))
    received = [r for r in device["trace"] if r.get("order", {}).get("operation") == "HALT"]
    check(len(received) == len(device["stops"]), "missing device HALT")
    for field in ("command_id", "stop_request_id"):
        ids = [r["order"].get(field) for r in received]
        check(all(map(text_id, ids)) and len(set(ids)) == len(ids), "invalid or duplicate HALT "+field)

    scope = ("schema_version", "source", "task_id", "control_generation")
    identity = scope + ("device_session", "command_id", "stop_request_id")
    stops, proof_by_generation = [], {}
    for record, delivery in zip(device["stops"], received):
        order = record["order"]
        sent, receipt = next(wire, {}), next(wire, {})
        request, ack = next(ledger, {}), next(ledger, {})
        msg = receipt.get("message", {})
        check(request.get("event") == "HALT_REQUESTED"
              and request["details"].get("order") == sent.get("order") == delivery["order"] == order
              and record["brake"]["stop_id"] == order["stop_request_id"], "stop order mismatch")
        req = order["stop_request_id"]
        check(msg.get("event") == ack.get("event") == "HALT_ACK"
              and all(k in msg and msg[k] == order[k] for k in identity)
              and all(k in e and e[k] == order[k] for e in (request, ack) for k in scope)
              and all(type(e["control_generation"]) is int for e in (request, ack))
              and ack["details"].get("command_id") == order["command_id"]
              and ack["details"].get("undispatched_command_id") == msg.get("undispatched_command_id")
              and ack.get("stop") == "STOPPING", "HALT_ACK identity")
        accepted, arrival, logged = order.get("accepted_at"), receipt.get("received"), ack.get("wall_monotonic_s")
        check(all(number(t) for t in (accepted, sent.get("sent"), delivery.get("received"), arrival,
                                      request.get("wall_monotonic_s"), logged))
              and accepted <= sent["sent"] <= arrival <= logged <= accepted+1
              and accepted <= request["wall_monotonic_s"] <= arrival
              and accepted-err <= delivery["received"] <= arrival+err, "HALT_ACK timing")
        stop = dict(request=req, command=order["command_id"], last=order["last_command_id"],
                    generation=order["control_generation"], interrupted=record["interrupted"],
                    ack_ms=round((logged-accepted)*1000, 3))
        row = next(ledger, {})
        if row.get("event") == "REST_TIMEOUT":
            check(name == "timeout" and number(row.get("wall_monotonic_s"))
                  and logged <= row["wall_monotonic_s"] and row["wall_monotonic_s"] > accepted+1
                  and any(r.get("withheld") == req for r in device["trace"]), "missing stop proof")
        else:
            packet = next(wire, {})
            evidence = packet.get("message", {})
            check(row.get("event") == "REST_CONFIRMED" and evidence.get("event") == "REST_SAMPLES"
                  and evidence == row["details"].get("evidence")
                  and all(k in evidence and evidence[k] == order[k] for k in identity)
                  and all(k in row and row[k] == order[k] for k in scope), "stop evidence identity")
            now = row.get("wall_monotonic_s")
            # Link.poll can receive several messages before the engine logs them.
            check(number(packet.get("received")) and number(now)
                  and arrival <= packet["received"] <= now and logged <= now
                  and not rest_error(evidence, order, profile["caps"], now)
                  and proof_time(evidence["samples"], order, packet["received"], err), "unconfirmed")
            stop.update(verify_stop(record, evidence, now, profile["joint_names"], err))
            proof_by_generation[order["control_generation"]] = (req, evidence["samples"][-1]["wall_s"])
        stops.append(stop)
    check(next(wire, None) is None and next(ledger, None) is None, "unmatched stop or receipt")
    return stops, proof_by_generation


def check_transport(name, profile, device, transport, events, task):
    """Common checks for both physically isolated Isaac exercises."""
    caps = profile["caps"]

    def select(event):
        return [row for row in events if row["event"] == event]

    transport_trace = transport["trace"]
    check(all(sum(k in r for k in ("sync", "order", "message")) == 1 for r in transport_trace), "transport record")
    sync=[r["sync"] for r in transport_trace if "sync" in r]
    check(len(sync)==(2 if name=="disconnect" else 1)
          and all(len(s["probes"])==12 and s==bounds(s["probes"]) for s in sync),"probes")
    err=max(s["error_s"] for s in sync)
    wire=[r["order"] for r in transport_trace if "order" in r]
    feedback=[r["message"] for r in transport_trace if "message" in r]
    check(wire==[r["order"] for r in device["trace"] if "order" in r] and
          all(isinstance(r, dict) and r.get("schema_version") == caps["schema_version"]
              and r.get("device_session")==caps["device_session"] and "task_id" in r
              and r["task_id"] in (None, task) and r.get("source")=="simulation"
              and type(r.get("control_generation")) is int for r in wire+feedback),"wire identity")
    for stream in (wire,feedback):
        numbers = [r.get("sequence_no") for r in stream]
        check(all(type(n) is int and n > 0 for n in numbers) and numbers == sorted(set(numbers)),
              "out of order")
    times = [r.get("sent") if "order" in r else r.get("received")
             for r in transport_trace if "order" in r or "message" in r]
    check(all(map(number, times)) and times == sorted(times), "transport timing")
    stops, proof_by_generation = verify_stops(name, transport_trace, device, events, profile, err)
    sent=[r["details"]["order"] for r in select("ORDER_SENT")]
    accepted_orders=[r["details"]["order"] for r in select("ORDER_ACCEPTED")]
    revoked={r["details"]["revoked_command"] for r in select("HALT_REQUESTED")
             if r["details"]["revoked_command"]}
    check(revoked <= {r["command_id"] for r in accepted_orders} and
          sent==[r for r in accepted_orders if r["command_id"] not in revoked],"accepted/sent")
    check(all(o["authorization_id"] for o in sent)
          and len({r["authorization_id"] for r in sent})==len(sent),"authorization reuse")
    trace=device["trace"]
    check(sent==[r for r in wire if r["operation"] in ("NORMAL","RECOVERY")],"wire dispatch")
    moves=[dict(r) for r in trace if "dispatch" in r]
    check([r["command_id"] for r in sent]==device["dispatches"]==[r["command"] for r in moves],"dispatch")
    completed=[r["details"]["command_id"] for r in select("SEGMENT_FINISHED")]
    check(completed==[r["command_id"] for r in feedback if r["event"]=="SEGMENT_FINISHED"]
          and len(completed)==len(set(completed)), "completion mismatch")
    return sync, err, stops, proof_by_generation, sent, accepted_orders, revoked, moves, completed, feedback


def verify_records(name, profile, device, transport, browser, ledger, photos, joint=False):
    caps=profile["caps"]
    check(profile["pid"]!=transport["pid"] and caps==capabilities(caps["device_session"])
          and profile["joint_names"]==[JOINTS, JOINTS] and profile["solver"]==[5,1]
          and capability_id(caps)==profile["capabilities_sha256"]==CAPABILITIES_SHA256,"capabilities")
    check(browser["name"] == name and browser.get("driver") == ("observer" if joint else None),
          "wrong browser run")
    task=device.get("task")
    check_terminal_views(browser, ledger, task)
    if joint:
        check(name in ("A","C","B") and browser["replay"].get("returned") is True,
              "missing joint interaction")
    events = ledger["events"]
    def select(event):
        return [row for row in events if row["event"]==event]
    requests = check_requests(name, browser, ledger, task)
    if joint:
        check_joint_assistance(name, browser, events, task, requests[0], legacy=legacy_camera(profile))
    accepted=select("VALIDATION_ACCEPTED")[0]
    check(ledger["task"] == task and accepted["details"]["capabilities"] == caps
          and browser["replay"].get("task_id") == task and browser["replay"].get("read_only") is True
          and profile["trial_id"] == device["trial"], "identity")
    (sync, err, stops, proof_by_generation, sent, accepted_orders, revoked, moves, completed,
     feedback) = check_transport(name, profile, device, transport, events, task)
    trace = device["trace"]
    if not legacy_camera(profile):
        verify_frames(trace, feedback, events, photos)
    for order,move in zip(sent,moves):
        check(move["task"]==task and move["generation"]==order["control_generation"]
              and order["valid_until_wall_s"]==order["capture_wall_monotonic_s"]+1
              and order["capture_wall_monotonic_s"]<=move["dispatch"]<=order["valid_until_wall_s"]-TIME_MARGIN_S,
              "dispatch scope")
        proof=proof_by_generation.pop(move["generation"],None)
        if proof:
            check(order["proof_id"]==proof[0] and proof[1]<=move["dispatch"]<=proof[1]+1-TIME_MARGIN_S,
                  "dispatch rest proof")
        else:
            check(order["proof_id"] is None and order["operation"]=="NORMAL", "reused stop proof")
        captured,=[r for r in trace if r.get("observation")==order["observation_id"]]
        observation,=[r["observation"] for r in feedback if r["event"]=="OBSERVATION"
                      and r["observation"]["observation_id"]==order["observation_id"]]
        finding,=[r["details"] for r in select("FINDING") if r["details"]["decision_id"]==order["decision_id"]]
        check(finding["observation_id"]==observation["observation_id"]
              and finding["raw_score"]==captured["delta"]==observation["embedding"][0]
              and observation["camera_ref"]==captured["camera"]
              and observation["capture_wall_monotonic_s"]==order["capture_wall_monotonic_s"]
              and observation["proposal"]["proposal_ref"]==order["proposal_ref"]
              and observation["proposal"]["operation"]==order["operation"], "observation binding")
        age=move["dispatch"]-captured["camera_start"]
        check(0<=age<=1-TIME_MARGIN_S and captured["camera"] in photos, "camera age")
        move["camera_age_ms"]=round(age*1000,3)
        check([r["order"] for r in trace if r.get("order",{}).get("command_id")==move["command"]]==[order],
              "received order")
        steps=[r for r in trace if "step" in r and r["command"]==move["command"]]
        expected_steps = 30 if name=="disconnect" else 58
        check(steps and [s["step"] for s in steps]==list(range(1,len(steps)+1)) and
              (name=="interrupt" or len(steps)==expected_steps)
              and steps[-1]["wall_s"]<=move["dispatch"]+order["max_wall_s"],"path length or deadline")
        stop_times=[r["received"] for r in trace if "order" in r and r["order"]["operation"]=="HALT"
                    and r["order"]["control_generation"]>move["generation"]]
        check(steps and (not stop_times or steps[-1]["wall_s"]<=min(stop_times)), "late movement")
        move["steps"]=len(steps)
        move["completed"]=move["command"] in completed
        move["age_ms"]=round(1000*(move.pop("dispatch")-order["capture_wall_monotonic_s"]),3)
        move.update({k:order[k] for k in ("observation_id","decision_id","authorization_id")})
    state=browser["last"]
    check(state["state"] == ("FAILED" if name in ("timeout", "disconnect") else "TERMINATED")
          and not state["allowed"], "terminal state")
    operations=[m["operation"] for m in moves]
    reasons=[v["reason_code"] for v in browser["views"] if v["reason_code"]]
    timeouts=[r["details"] for r in select("DECISION_TIMEOUT")]
    if name in ("A","pause"):
        check(operations==["NORMAL","NORMAL"] and "SLEEVE_ONLY" in reasons, "A did not release")
        if name=="pause":
            check(any(v["state"]=="PAUSED" and v["stop"]=="CONFIRMED" for v in browser["views"])
                  and len(select("VALIDATION_ACCEPTED"))==2 and len(select("UI_SESSION_LOST"))==1
                  and len(select("UI_REBOUND"))==1, "pause/resume")
            lost=events.index(select("UI_SESSION_LOST")[0])
            rebound=events.index(select("UI_REBOUND")[0])
            resume=events.index(select("VALIDATION_ACCEPTED")[-1])
            check(lost<rebound<resume and all(r["event"]!="ORDER_SENT" for r in events[:resume])
                  and [i["action"] for i in browser["intents"]]==["START","PAUSE","RESUME","TERMINATE"],
                  "automatic resumption")
    elif name=="B":
        check(operations==["RECOVERY","NORMAL"] and state["attempts"]==1 and
              len(select("RECOVERY_VERIFIED"))==1 and "SLEEVE_ONLY" in reasons, "B recovery")
        proof=select("RECOVERY_VERIFIED")[0]["details"]["evidence"]
        geometry,=[r for r in trace if r.get("geometry")==proof["observation_id"]]
        check(proof["source"]=="geometry_diagnostic" and proof["status"]=="HELD"
              and geometry["patch_m"][2]>=.15 and dist(geometry["patch_m"],geometry["tip_m"])<=.12,
              "geometry recheck")
    elif name=="C":
        missing = "MODEL_OR_CALIBRATION_UNAVAILABLE" if legacy_camera(profile) else "GRASP_SENSOR_UNAVAILABLE"
        check(not moves and missing in reasons, "C dispatch")
        if not joint and not legacy_camera(profile):
            check_joint_assistance(name, browser, events, task, requests[0])
    elif name=="timeout":
        check(not moves and state["stop"]=="UNCONFIRMED" and "REST_TIMEOUT" in reasons and
              not state["allowed"] and any("withheld" in r for r in trace), "ACK only")
    elif name=="interrupt":
        check(operations==["RECOVERY"] and not completed and 0<moves[0]["steps"]<58
              and state["result"]["local_recovery"]=="UNCONFIRMED" and
              any(s["interrupted"]==moves[0]["command"] for s in stops), "not interrupted")
    elif name=="disconnect":
        check(len(sync)==2 and len(moves)==1 and not completed and any("disconnected" in r for r in trace) and
              any(r["details"]["reason"]=="EXPLICIT_DEVICE_RECHECK" for r in select("HALT_REQUESTED"))
              and "ADAPTER_DISCONNECTED" in reasons, "reconnect")
    elif name=="deadline":
        check(not moves and "THREE_UNUSABLE" in reasons and len(timeouts)==3 and
              all(t["worker_exit_confirmed"] and t["worker_exit_s"]<=2 for t in timeouts),"hard timeout")
    if name!="timeout":
        check(state["stop"]=="CONFIRMED", "final rest")
    if name in ("A","pause","B"):
        check(all(m["completed"] for m in moves),"incomplete motion")
    return dict(case=name,edge=browser["edge"],task=task,trial=device["trial"],request=accepted["request_id"],
                request_ids=requests,source_sha256=profile.get("source_sha256"),commit=profile.get("commit"),
                replay_events=browser["replay"]["count"],
                session=caps["device_session"],capabilities_sha256=capability_id(caps),
                sync_error_ms=round(err*1000,4),handshakes=len(sync),state=state["state"],stop=state["stop"],
                reasons=reasons, scorer_timeouts=timeouts,
                accepted_count=len(accepted_orders),revoked=sorted(revoked),
                recovery=state["result"]["local_recovery"],moves=moves,stops=stops)


CASES = ("A","C","B","timeout","interrupt","disconnect","pause","deadline")


def check_ids(rows, revision=None, *, inventory=SOURCES):
    check(rows, "empty run")
    sources = rows[0].get("source_sha256")
    check(isinstance(sources, dict) and set(sources) == set(inventory)
          and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in sources.values()),
          "source inventory")
    check(all(r.get("source_sha256") == sources for r in rows), "mixed execution sources")
    check(all(r.get("commit") == rows[0].get("commit") for r in rows), "mixed execution revisions")
    if revision is not None:
        check(isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision), "invalid commit")
        if revision in LEGACY:
            fingerprint = sha256(json.dumps(sources, sort_keys=True, separators=(",",":")).encode()).hexdigest()
            check(rows[0]["commit"] is None and fingerprint == LEGACY[revision], "legacy source revision")
        else:
            check(rows[0]["commit"] == revision, "case revision")
            expected = revision_sources(revision, inventory)
            for path in inventory:
                check(sources[path] in expected[path], "source revision "+path)
    requests = [request for row in rows for request in row["request_ids"]]
    check(len(requests) == len(set(requests)), "cross-task request reuse")
    for field in ("task","trial","session","request"):
        check(len({r[field] for r in rows})==len(rows),field)
    for field in ("command","decision_id","authorization_id","observation_id"):
        ids=[m[field] for row in rows for m in row["moves"]]
        check(len(ids)==len(set(ids)), "cross-task reuse "+field)


def index_rows(rows, launch, revision=None):
    commit = launch.get("commit")
    check(isinstance(commit, str) and (revision is None or commit == revision), "launch revision")
    check_ids(rows, commit)
    # Preserve the original indexes only after checking all newly derived fields.
    if commit in LEGACY:
        return [{k:v for k,v in r.items() if k not in ("request_ids","source_sha256","commit")} for r in rows]
    return rows


def verify(root, revision=None):
    check((root/"complete.json").is_file(),"batch incomplete")
    launch=load(root/"launch.json")
    check(launch["batch"] in ("web-check","web-joint"), "wrong batch")
    joint = launch["batch"] == "web-joint"
    rows = [verify_case(root/name, joint) for name in (CASES[:3] if joint else CASES)]
    rows = index_rows(rows, launch, revision)
    check(load(root/"profile.json")["script_sha256"] ==
          load(root/"A"/"profile.json")["source_sha256"]["tools/simulation/a3/workstation.py"],
          "workstation source")
    return dict(scope="isolated left sleeve only",launch=launch,rows=rows,
                root_sha256={k:sha256((root/k).read_bytes()).hexdigest()
                             for k in ("profile.json","complete.json","launch.json")})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--compare",type=Path)
    parser.add_argument("--revision", help="expected full Git commit of this run")
    args=parser.parse_args()
    result=verify(args.path, args.revision)
    if args.compare:
        check(result==load(args.compare),"manifest")
    if args.out:
        with args.out.open("x", encoding="utf8",newline="\n") as f:
            json.dump(result,f,indent=2)
            f.write("\n")
    for r in result["rows"]:
        print(r["case"],r["state"],r["stop"],len(r["moves"]),r["reasons"])
