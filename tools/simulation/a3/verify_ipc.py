"""Recompute cross-process trials without launching Kit or enabling online control."""
import argparse
import hashlib
import json
from pathlib import Path

from a3.adapter.ipc import VERSION, DOMAIN, bounds, proof_time
from a3.core.assembly import capability_id
from a3.core.detectors import number
from a3.core.guards import Profile, SCHEMA, text_id
from .verify_rest import EXPECTED, check, load, verify_trial

IDENTITY = ("source", "device_session", "schema_version", "profile_version")


def check_action(action, caps, previous_sample, grants):
    # A new manifest must be verifiable without trusting a prior file digest.
    check(isinstance(action, dict) and action.get("operation") == "STEP", "step action")
    check(all(action.get(k) == caps[k] for k in IDENTITY + ("clock_domain",)),
          "action identity")
    check(all(text_id(action.get(k)) for k in ("command_id", "task_id", "trial_id", "authorization_id")),
          "action identifiers")
    grant = action["authorization_id"]
    check(grant not in grants, "reused authorization")
    # Identical QPC value copied by the core, never a recomputed measurement.
    check(number(action.get("sample_s")) and action["sample_s"] == previous_sample,
          "previous confirmed sample")
    check(number(action.get("received")) and 0 <= action["received"] - previous_sample <= .998,
          "stale receipt")
    grants.add(grant)


def verify(path):
    profile = load(path/"frozen.json")
    caps = profile["caps"]
    check(caps["adapter_version"] == VERSION and caps["clock_domain"] == DOMAIN and
          caps.get("source") == "simulation" and text_id(caps.get("device_session")) and
          caps.get("schema_version") == SCHEMA and caps.get("profile_version") == Profile().version and
          caps["mode"] == "isolated_stop_lab" and profile["capabilities_sha256"] == capability_id(caps), "caps")
    check(profile["dof_types"] == {"left":[0]*30,"right":[0]*30}, "joint types")
    check([tuple(pair) for pair in profile["plan"]] == EXPECTED, "schedule")
    link = load(path/"link.json")
    check(link["device_pid"] != link["core_pid"], "process identity")
    trials, commands, rows = {}, [], []
    grants = set()
    previous_sample = None
    for i, preset in enumerate([None]+EXPECTED):
        device = load(path/("device-%02d.json"%i))
        core = load(path/("core-%02d.json"%i))
        order = core["order"]
        check(order == device["order"] and type(order.get("control_generation")) is int
              and order["control_generation"] == i+1, "orders")
        check(order.get("operation") == "HALT" and all(order.get(k) == caps[k] for k in IDENTITY),
              "halt identity")
        if preset:
            check_action(device.get("action"), caps, previous_sample, grants)
        else:
            check(device["action"] is None, "boot action")
        sync = core["sync"]
        check(sync == bounds(sync["probes"]), "clock probes")
        err = sync["error_s"]
        first, last = core["messages"][0], core["messages"][-1]
        check(order["accepted_at"] <= device["halt_received"]-err and
              device["brake"]["end_s"]+err <= first["received"], "transport ordering")
        check(proof_time(last["message"]["samples"], order, last["received"], err), "clock margin")
        check(device["dispatches_before"] == i, "dispatch count")
        check(device.keys() & core.keys() == {"order"}, "conflicting IPC records")
        row = verify_trial({**device, **core}, profile)
        previous_sample = last["message"]["samples"][-1]["wall_s"]
        row.update(accepted_s=order["accepted_at"], device_received_s=device["halt_received"],
                   ack_s=first["received"], confirmed_s=last["accepted_end"],
                   error_bound_ms=err*1000, offset_ms=sync["offset_s"]*1000,
                   generation=order["control_generation"], halt_command=order["command_id"])
        if preset:
            a = device["action"]
            check((a["side"], a["pose"]) == preset, "pose")
            check(core["state"] == "PAUSED" and core["authority"] == "NONE", "authority")
            check(a["task_id"] not in trials and a["trial_id"] not in trials.values(), "id reuse")
            check(type(a.get("control_generation")) is int and a["control_generation"] == i and
                  a.get("proof_id") == rows[-1]["proof_id"], "stale permit")
            check(0 <= a["dispatch"]-a["sample_s"] <= 1 and
                  a["completed"]+err <= order["accepted_at"], "stale dispatch")
            check(device["rejected"] == [dict(reject=r,count=i) for r in ("DUPLICATE","OLD_GENERATION")],
                  "replay")
            trials[a["task_id"]] = a["trial_id"]
            commands.append(a["command_id"])
            row.update(action=a, cancelled=device["cancelled"], rejected=device["rejected"],
                       state=core["state"], authority=core["authority"])
        rows.append(row)
    check(len({r["proof_id"] for r in rows}) == len(rows), "stop reuse")
    check(trials == link["trials"] and commands == link["dispatches"] and len(set(commands)) == 8, "link")
    check([e["details"]["evidence"]["stop_request_id"] for e in load(path/"events.json")
           if e["event"]=="REST_CONFIRMED"] == [r["proof_id"] for r in rows], "journal")
    return dict(scope="Runtime HALT and isolated fixed-step IPC only", launch=load(path/"launch.json"),
                caps=caps, capabilities_sha256=capability_id(caps), link=link, trials=rows,
                sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(path.glob("*.json"))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    value = verify(args.path)
    if args.manifest:
        check(value == load(args.manifest), "manifest")
    if args.out:
        with args.out.open("x",encoding="utf8") as out:
            json.dump(value, out, indent=2, allow_nan=False)
            out.write("\n")
    for trial in value["trials"]:
        print(trial["label"], trial["elapsed_ms"], "ms", trial["n"], "samples")
