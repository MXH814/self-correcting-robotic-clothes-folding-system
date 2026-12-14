"""Exercise the joined v1 contract over loopback HTTP with a controlled software clock."""
import argparse
import json
import sys
import threading
from contextlib import ExitStack
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from a3.adapter import create_adapter
from a3.core import Engine
from a3.core.assembly import capability_id
from a3.core.fixtures import FakeAdapter, FakeClock, intent
from a3.core.guards import SCHEMA, capabilities_error, rest_error
from a3.gateway.server import Gateway
from a3.run import SYNTHETIC_ADAPTER_PROFILE as PROFILE


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def trace(gate, sink, events, task, case):
    """Reconcile independent controller, transport and software sink records."""
    caps = gate.capabilities()
    trial = gate.trials[task]
    require(trial and gate.trials == {task: trial}, "trial mapping")
    require(all(e["task_id"] == task and e["source"] == "synthetic"
                and e["schema_version"] == SCHEMA for e in events), "event scope")
    times = [e["wall_monotonic_s"] for e in events]
    require(times == sorted(times), "wall clock regression")
    rows = [e for e in gate.audit if e["kind"] == "DISPATCH_SYNTHETIC"]
    orders = [e["details"]["order"] for e in events if e["event"] == "ORDER_ACCEPTED"]
    finished = [e for e in events if e["event"] == "SEGMENT_FINISHED"]
    expected = {"A": 3, "B": 4, "C": 0}[case]
    require(len(rows) == len(orders) == len(finished) == len(sink.executed) == expected,
            "dispatch count " + case)
    require(len({o["command_id"] for o in orders}) == expected, "reused command")
    require(len({o["authorization_id"] for o in orders}) == expected, "reused authorization")
    require(all(m["task_id"] == task and m["trial_id"] == trial for m in gate.audit
                if m["kind"] in ("DISPATCH_SYNTHETIC", "FINISH")), "trial drift")
    observations = {e["details"]["observation_id"]: e["details"] for e in events
                    if e["event"] == "OBSERVATION"}
    motions = []
    for order, row, executed, end in zip(orders, rows, sink.executed, finished):
        require(order == executed and row["trial_id"] == trial and row["task_id"] == task
                and order["task_id"] == task and order["device_session"] == caps["device_session"]
                and row["command_id"] == order["command_id"] == end["details"]["command_id"]
                and row["control_generation"] == order["control_generation"] == end["control_generation"],
                "foreign motion")
        require(order["capture_wall_monotonic_s"] <= row["wall_s"] <= order["valid_until_wall_s"]
                and row["wall_s"] <= end["wall_monotonic_s"], "motion timestamps")
        obs = observations[order["observation_id"]]
        require(obs["decision_id"] == order["decision_id"] and obs["stage"] == order["stage"]
                and obs["capture_wall_monotonic_s"] == order["capture_wall_monotonic_s"],
                "observation mismatch")
        motions.append(dict(operation=order["operation"], stage=order["stage"],
                            observation_id=order["observation_id"], authorization_id=order["authorization_id"],
                            generation=order["control_generation"], decision_id=order["decision_id"],
                            command_id=row["command_id"], capture_s=order["capture_wall_monotonic_s"],
                            dispatch_s=row["wall_s"], finish_sim_s=end["details"]["device_sim_s"]))
    normal = [m["stage"] for m in motions if m["operation"] == "NORMAL"]
    require(normal == ([] if case == "C" else ["LEFT", "RIGHT", "FINISH"]), "normal stages")
    require(sum(m["operation"] == "RECOVERY" for m in motions) == int(case == "B"), "recovery count")

    halt = [e["details"]["order"] for e in events if e["event"] == "HALT_REQUESTED"][-1]
    ack = [e for e in events if e["event"] == "HALT_ACK"
           and e["details"]["command_id"] == halt["command_id"]]
    require(len(ack) == 1 and ack[0]["stop"] == "STOPPING", "missing or unlocking ACK")
    proof = [e for e in events if e["event"] == "REST_CONFIRMED"
             and e["details"]["evidence"]["stop_request_id"] == halt["stop_request_id"]]
    stop = dict(stop_request_id=halt["stop_request_id"], command_id=halt["command_id"],
                generation=halt["control_generation"], accepted_s=halt["accepted_at"],
                ack_s=ack[0]["wall_monotonic_s"])
    if case == "C":
        require(not proof and any(e["event"] == "REST_TIMEOUT" for e in events), "ACK alone")
        timeout = next(e for e in events if e["event"] == "REST_TIMEOUT")
        require(timeout["wall_monotonic_s"] - stop["accepted_s"] > 1, "premature timeout")
        stop.update(timeout_s=timeout["wall_monotonic_s"])
    else:
        require(len(proof) == 1, "missing or repeated rest evidence")
        msg = proof[0]["details"]["evidence"]
        now = proof[0]["wall_monotonic_s"]
        require(msg["task_id"] == halt["task_id"] == task and msg["device_session"] == caps["device_session"]
                and msg["control_generation"] == halt["control_generation"]
                and msg["last_command_id"] == motions[-1]["command_id"]
                and stop["accepted_s"] <= stop["ack_s"] <= now
                and rest_error(msg, halt, caps, now) is None, "rest evidence")
        # Perturb one fact at a time without replaying any action.
        moving = deepcopy(msg)
        moving["samples"][-1]["velocities"]["joint"] = .011
        invalid = [(dict(msg, queue_empty=False), now, "REST_QUEUE_OR_BARRIER"),
                   (dict(msg, barrier_installed=False), now, "REST_QUEUE_OR_BARRIER"),
                   (dict(msg, segment_active=True), now, "REST_QUEUE_OR_BARRIER"),
                   (dict(msg, stop_request_id="other"), now, "REST_IDENTITY"),
                   (dict(msg, clock_domain="other"), now, "REST_IDENTITY"),
                   (dict(msg, samples=msg["samples"][:5]), now, "REST_COUNT"),
                   (moving, now, "REST_MOTION"),
                   (msg, halt["accepted_at"] + 1.01, "REST_TIMEOUT")]
        for corrupt, received, reason in invalid:
            require(rest_error(corrupt, halt, caps, received) == reason, reason)
        stop.update(negative_checks=len(invalid), confirmed_s=now, samples=msg["samples"],
                    last_command_id=msg["last_command_id"],
                    barrier_installed=msg["barrier_installed"], queue_empty=msg["queue_empty"],
                    segment_active=msg["segment_active"])
    return dict(task_id=task, trial_id=trial, device_session=caps["device_session"],
                motions=motions, last_stop=stop)


def exercise(case):
    clock = FakeClock()
    sink = FakeAdapter(clock, case)
    gate = create_adapter(dict(mode="synthetic", clock=clock, sink=sink))
    caps = gate.capabilities()
    require(caps["adapter_version"] == "zhang-gate/2" and caps["source"] == "synthetic",
            "review changed adapter")
    with ExitStack() as stack:
        engine = stack.enter_context(Engine(gate, clock=clock, inline=True, profile=PROFILE))
        server = stack.enter_context(Gateway(engine))
        worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        stack.callback(worker.join)
        stack.callback(server.shutdown)
        token = ""

        def api(path, body=None, expected=200):
            client = HTTPConnection(*server.server_address, timeout=5)
            try:
                client.request("GET" if body is None else "POST", "/api/v1/" + path,
                               None if body is None else json.dumps(body),
                               {"Content-Type": "application/json", "Origin": server.origin,
                                "Authorization": "Bearer " + token})
                response = client.getresponse()
                require(response.status == expected, (path, response.status, expected))
                return json.loads(response.read())
            finally:
                client.close()

        key = next(k for k, (role, _) in server.keys.items() if role == "HOUSEHOLD")
        token = api("session", {"key": key})["token"]
        user = server.principal(token)

        def tick():
            clock.advance(.05)
            engine.heartbeat(user)
            engine.tick()

        for _ in range(3):
            tick()
        packet = api("snapshot")
        require(packet == api("snapshot?after=0"), "initial cursor")
        view = packet["view"]
        require(view["source"] == "synthetic" and view["schema_version"] == SCHEMA
                and view["profile_version"] == PROFILE.version and view["remaining"]["attempts"] == 1,
                "web profile")
        start = intent(view, "START", profile_version=PROFILE.version, prepared=True)
        del start["source"], start["schema_version"]
        api("intents", dict(start, source="simulation"), 422)
        require(api("intents", start, 202)["disposition"] == "QUEUED", "queue")
        for _ in range(150):
            tick()
            view = engine.snapshot(user)["view"]
            if view["state"] in ("COMPLETED", "FAILED", "TERMINATED"):
                break
        task = view["task_id"]
        duplicate = api("intents", start)
        require(task and duplicate["disposition"] == "DUPLICATE"
                and duplicate["original"]["task_id"] == task, "duplicate")
        conflict = dict(start, payload=dict(start["payload"], prepared=False))
        require(api("intents", conflict, 409)["reason_code"] == "IDEMPOTENCY_CONFLICT", "conflict")
        tick()
        live = api("snapshot")["view"]
        state = ("FAILED", "UNCONFIRMED") if case == "C" else ("COMPLETED", "CONFIRMED")
        require(live == engine.snapshot(user)["view"] and live["task_id"] == task
                and live["attempts"] == int(case == "B") and (live["state"], live["stop"]) == state
                and not live["evaluation_eligible"], (case, live["state"], live["stop"]))
        record = api("tasks/" + task + "/record")
        require(record["source"] == "replay" and record["read_only"] and not record["view"]["allowed"]
                and record["view"]["task_id"] == task and record["result"] == live["result"], "replay")
        events = engine.record(user, task)["events"]
        require(any(e["event"] == "VALIDATION_ACCEPTED" and e["request_id"] == start["request_id"]
                    for e in events), "start not linked to task")
        result = trace(gate, sink, events, task, case)
        return dict(result, case=case, request_id=start["request_id"], state=live["state"],
                    stop=live["stop"], result=live["result"], clock_domain=caps["clock_domain"], units=caps["channels"],
                    capabilities_sha256=capability_id(caps))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write a new JSON file, never overwrite a run")
    args = parser.parse_args()
    require(SCHEMA == "folding-a3/1" and PROFILE.version == "shirt-1", "review changed contract")
    runs = [exercise(case) for case in "ABC"]
    for key in ("task_id", "trial_id"):
        require(len({r[key] for r in runs}) == len(runs), "reused " + key)
    probe = create_adapter({"mode": "isolated_simulation"}).capabilities()
    issue = capabilities_error(probe, PROFILE, "simulation")
    require(probe["adapter_version"] == "isaac-probe/1" and probe["operations"] == ["HALT"]
            and issue == "UNSUPPORTED_EVIDENCE", "review changed simulator capabilities")
    report = dict(schema_version=SCHEMA, profile_version=PROFILE.version, adapter_version="zhang-gate/2",
                  source="synthetic", clock="FakeClock", evaluation_eligible=False,
                  simulator_probe=probe["adapter_version"], simulator_block=issue, runs=runs)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
    for row in runs:
        print(row["case"], row["state"], row["stop"], "synthetic dispatches", len(row["motions"]))
    print("Local capability probe (no Isaac connection):", issue)


if __name__ == "__main__":
    main()
