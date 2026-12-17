"""Reconcile web-check or observed web-joint runs without issuing a command."""
import argparse
from hashlib import sha256
import json
from math import dist
from pathlib import Path
import sqlite3

from a3.adapter.ipc import bounds, proof_time
from a3.adapter.sleeve import CAPABILITIES_SHA256, JOINTS, TIME_MARGIN_S, capabilities
from a3.core.assembly import capability_id
from a3.core.guards import rest_error
from .verify_rest import check, load, speeds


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


def verify_records(name, profile, device, transport, browser, ledger, photos, joint=False):
    caps=profile["caps"]
    check(profile["pid"]!=transport["pid"] and caps==capabilities(caps["device_session"])
          and profile["joint_names"]==[JOINTS, JOINTS] and profile["solver"]==[5,1]
          and capability_id(caps)==profile["capabilities_sha256"]==CAPABILITIES_SHA256,"capabilities")
    check(browser["name"] == name and browser.get("driver") == ("observer" if joint else None),
          "wrong browser run")
    if joint:
        check(name in ("A","C","B") and browser["replay"].get("returned") is True
              and [i["action"] for i in browser["intents"]] == ["START","TERMINATE"],
              "missing joint interaction")
        check(any(v["state"]=="WAITING_ASSISTANCE" and v["stop"]=="CONFIRMED"
                  and v["task_id"]==device["task"] and v["reason_code"]==(
                      "MODEL_OR_CALIBRATION_UNAVAILABLE" if name=="C" else "SLEEVE_ONLY")
                  for v in browser["views"]), "joint assistance")
    events, task_id, terminal, stored = (ledger[k] for k in ("events","task","terminal","view"))
    def select(event):
        return [row for row in events if row["event"]==event]
    accepted=select("VALIDATION_ACCEPTED")[0]
    task=device["task"]
    check(task_id==task and terminal==browser["last"]["state"]
          and all(stored[k]==browser["last"][k] for k in ("state","stop","result","control_generation"))
          and browser["replay"]["count"]==sum(e["task_id"]==task for e in events)
          and accepted["details"]["capabilities"]==caps, "persisted result or replay mismatch")
    check(task and task==accepted["task_id"]==browser["last"]["task_id"]==browser.get("replay",{}).get("task_id")
          and browser["replay"]["read_only"] and browser["last"]["source"]=="simulation"
          and accepted["request_id"]==browser["intents"][0]["request_id"]
          and profile["trial_id"]==device["trial"],"identity")
    sync=[r["sync"] for r in transport["trace"] if "sync" in r]
    check(len(sync)==(2 if name=="disconnect" else 1)
          and all(len(s["probes"])==12 and s==bounds(s["probes"]) for s in sync),"probes")
    err=max(s["error_s"] for s in sync)
    wire=[r["order"] for r in transport["trace"] if "order" in r]
    feedback=[r["message"] for r in transport["trace"] if "message" in r]
    check(wire==[r["order"] for r in device["trace"] if "order" in r] and
          all(r["device_session"]==caps["device_session"] and r["task_id"] in (None,task)
              and r["source"]=="simulation" for r in wire+feedback),"wire identity")
    for stream in (wire,feedback):
        numbers=[r["sequence_no"] for r in stream]
        check(numbers==sorted(set(numbers)), "out of order")
    check([r for r in wire if r["operation"]=="HALT"]==[s["order"] for s in device["stops"]],
          "missing HALT")
    delivered=[r["details"]["order"] for r in select("HALT_REQUESTED")
               if r["details"]["reason"]!="ADAPTER_DISCONNECTED"]
    check(delivered==[s["order"] for s in device["stops"]], "stop order mismatch")
    confirmations={r["details"]["evidence"]["stop_request_id"]:r for r in select("REST_CONFIRMED")}
    stops=[]
    proof_by_generation={}
    for record in device["stops"]:
        order=record["order"]
        req=order["stop_request_id"]
        ack,=[r for r in select("HALT_ACK") if r["details"]["command_id"]==order["command_id"]]
        check(record["brake"]["stop_id"]==req and ack["stop"]=="STOPPING"
              and ack["wall_monotonic_s"]>=order["accepted_at"], "ACK identity")
        stop=dict(request=req, command=order["command_id"], last=order["last_command_id"],
                  generation=order["control_generation"], interrupted=record["interrupted"],
                  ack_ms=round((ack["wall_monotonic_s"]-order["accepted_at"])*1000,3))
        if req in confirmations:
            row=confirmations.pop(req)
            msg=row["details"]["evidence"]
            now=row["wall_monotonic_s"]
            check(msg in feedback and ack["wall_monotonic_s"] <= now and
                  all(msg[k]==order[k] for k in ("device_session","task_id","control_generation","command_id"))
                  and not rest_error(msg,order,caps,now),"unconfirmed")
            stop.update(verify_stop(record,msg,now,profile["joint_names"],err))
            proof_by_generation[order["control_generation"]]=(req,msg["samples"][-1]["wall_s"])
        else:
            check(name=="timeout" and select("REST_TIMEOUT") and
                  any(r.get("withheld")==req for r in device["trace"]),"missing stop proof")
        stops.append(stop)
    check(not confirmations, "unmatched stop")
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
    moves=[r for r in trace if "dispatch" in r]
    check([r["command_id"] for r in sent]==device["dispatches"]==[r["command"] for r in moves],"dispatch")
    completed=[r["details"]["command_id"] for r in select("SEGMENT_FINISHED")]
    check(completed==[r["command_id"] for r in feedback if r["event"]=="SEGMENT_FINISHED"]
          and len(completed)==len(set(completed)), "completion mismatch")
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
    check(state["evaluation_eligible"] is False and state["result"]["quality"]=="NOT_ASSESSED"
          and not state["result"]["autonomous_success"]
          and state["state"]==("FAILED" if name in ("timeout","disconnect") else "TERMINATED")
          and not state["allowed"] and not state["result"]["manual"],"terminal state")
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
        check(not moves and "MODEL_OR_CALIBRATION_UNAVAILABLE" in reasons,"C dispatch")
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
                replay_events=browser["replay"]["count"],
                session=caps["device_session"],capabilities_sha256=capability_id(caps),
                sync_error_ms=round(err*1000,4),handshakes=len(sync),state=state["state"],stop=state["stop"],
                reasons=reasons, scorer_timeouts=timeouts,
                accepted_count=len(accepted_orders),revoked=sorted(revoked),
                recovery=state["result"]["local_recovery"],moves=moves,stops=stops)


CASES = ("A","C","B","timeout","interrupt","disconnect","pause","deadline")


def check_ids(rows):
    for field in ("task","trial","session","request"):
        check(len({r[field] for r in rows})==len(rows),field)
    for field in ("command","decision_id","authorization_id","observation_id"):
        ids=[m[field] for row in rows for m in row["moves"]]
        check(len(ids)==len(set(ids)), "cross-task reuse "+field)


def verify(root):
    check((root/"complete.json").is_file(),"batch incomplete")
    launch=load(root/"launch.json")
    check(launch["batch"] in ("web-check","web-joint"), "wrong batch")
    joint = launch["batch"] == "web-joint"
    rows = [verify_case(root/name, joint) for name in (CASES[:3] if joint else CASES)]
    check_ids(rows)
    return dict(scope="isolated left sleeve only",launch=launch,rows=rows,
                root_sha256={k:sha256((root/k).read_bytes()).hexdigest()
                             for k in ("profile.json","complete.json","launch.json")})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--compare",type=Path)
    args=parser.parse_args()
    result=verify(args.path)
    if args.out:
        with args.out.open("x", encoding="utf8",newline="\n") as f:
            json.dump(result,f,indent=2)
            f.write("\n")
    if args.compare:
        check(result==load(args.compare),"manifest")
    for r in result["rows"]:
        print(r["case"],r["state"],r["stop"],len(r["moves"]),r["reasons"])
