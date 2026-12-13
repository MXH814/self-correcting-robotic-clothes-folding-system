"""A3 synthetic boundary examples. No sockets, robot, model or authority.

Run without arguments to check the examples. --part ui/core/adapter prints
JSON Lines. The outer case/step metadata belongs to the test runner.
These are projections of separate snapshots, not a full task trace.
"""
import argparse
import json

SCHEMA = "folding-a3/1"
PORTS = {
    "ui": ("intent", "view"),
    "core": ("intent", "view", "order", "feedback"),
    "adapter": ("order", "feedback"),
}


def sample(case, step, kind, task, gen, **fields):
    return dict(case=case, step=step, kind=kind, message=dict(
        schema_version=SCHEMA, source="synthetic", task_id=task,
        control_generation=gen, **fields))


def intent(case, step, task, gen, action, request, **data):
    return sample(case, step, "intent", task, gen, request_id=request,
                  idempotency_key="key-"+request, action=action, payload=data)


def view(case, step, task, gen, seq, state, stop, owner, allowed, reason, **extra):
    return sample(case, step, "view", task, gen, sequence_no=seq, state=state,
                  stop=stop, authority=owner, allowed=allowed, reason_code=reason,
                  evaluation_eligible=False, **extra)


def examples():
    yield intent("A", 1, None, None, "START", "r1", profile_version="shirt-1", prepared=False)
    yield view("A", 2, None, None, 1, "READY", "CONFIRMED", "NONE", [],
               "PREPARATION_REQUIRED", request_id="r1")
    yield intent("A", 3, None, None, "START", "r2", profile_version="shirt-1", prepared=True)
    yield view("A", 4, "tA", 1, 1, "RUNNING", "NOT_REQUESTED", "AUTO",
               ["PAUSE", "TERMINATE"], None, request_id="r2")

    # An identical order on the wire must not create another motion.
    for step in (1, 2):
        yield sample("B", step, "order", "tB", 2, command_id="c9",
                     sequence_no=7, operation="RECOVERY", decision_id="d3",
                     profile_version="shirt-1", observation_id="o4",
                     clock_domain="fixture", capture_wall_monotonic_s=7.0,
                     valid_until_wall_s=8.0, proposal_ref="fixture:p3")
    yield sample("B", 3, "feedback", "tB", 2, command_id="c9", sequence_no=8,
                 event="SEGMENT_FINISHED", evidence_ref="fixture:segment")
    yield view("B", 4, "tB", 2, 19, "RECOVERING", "NOT_REQUESTED", "NONE",
               ["TERMINATE"], "HOLD_CHECK_PENDING", attempts=1)

    yield sample("C", 1, "order", "tC", 4, command_id="c10", sequence_no=9,
                 operation="HALT", stop_request_id="s4")
    yield sample("C", 2, "feedback", "tC", 4, command_id="c10", sequence_no=10,
                 event="HALT_ACK", stop_request_id="s4")
    yield view("C", 3, "tC", 4, 15, "WAITING_ASSISTANCE", "STOPPING", "NONE",
               ["TERMINATE"], "REST_PENDING")
    yield view("C", 4, "tC", 5, 16, "FAILED", "UNCONFIRMED", "NONE", [],
               "REST_TIMEOUT")

    yield view("D", 1, "tD", 2, 11, "WAITING_ASSISTANCE", "CONFIRMED", "NONE",
               ["TAKE_CONTROL", "TERMINATE"], "HELP_REQUESTED")
    yield intent("D", 2, "tD", 2, "TAKE_CONTROL", "r3")
    yield view("D", 3, "tD", 3, 12, "ASSISTING", "CONFIRMED", "MANUAL",
               ["ADJUST", "RETURN", "TERMINATE"], None, request_id="r3")
    yield intent("D", 4, "tD", 3, "RETURN", "r4")
    yield view("D", 5, "tD", 4, 13, "VALIDATING", "STOPPING", "NONE",
               ["TERMINATE"], "REST_PENDING", request_id="r4")
    yield view("D", 6, "tD", 4, 14, "WAITING_ASSISTANCE", "CONFIRMED", "NONE",
               ["TAKE_CONTROL", "TERMINATE"], "RETURN_CHECK_FAILED", request_id="r4")

    yield view("E", 1, "tE", 6, 24, "COMPLETED", "CONFIRMED", "NONE", [],
               "MISSING_LANDMARKS", result=dict(local_recovery="HELD", help_requested=True,
               manual=True, quality="NOT_ASSESSED", autonomous_success=False))

    yield sample("F", 1, "order", "tF", 5, command_id="c12", sequence_no=24,
                 operation="HALT", stop_request_id="s5")
    yield sample("F", 2, "feedback", "tF", 4, command_id="c11", sequence_no=23,
                 event="SEGMENT_FINISHED", evidence_ref="fixture:old")
    yield view("F", 3, "tF", 5, 25, "PAUSED", "STOPPING", "NONE",
               ["TERMINATE"], "OLD_GENERATION")


def check(rows):
    def require(ok, name):
        if not ok:
            raise ValueError(name)
    require(set(row["case"] for row in rows) == set("ABCDEF"), "case coverage")
    for case in "ABCDEF":
        group = [r for r in rows if r["case"] == case]
        require([r["step"] for r in group] == list(range(1, len(group)+1)), case)
    for row in rows:
        m = row["message"]
        require(m["source"] == "synthetic" and m["schema_version"] == SCHEMA, "identity")
        require(row["kind"] in PORTS["core"], "unknown port")
        if row["kind"] != "view":
            continue
        require(m["evaluation_eligible"] is False, "eligibility")
        require("ADJUST" not in m["allowed"] or
                (m["authority"] == "MANUAL" and m["state"] == "ASSISTING"), "manual lock")
        require("TAKE_CONTROL" not in m["allowed"] or
                (m["stop"] == "CONFIRMED" and m["authority"] == "NONE"), "takeover lock")
        if m["stop"] in ("STOPPING", "UNCONFIRMED"):
            require(set(m["allowed"]) <= {"TERMINATE"} and m["authority"] == "NONE", "stop")
    cases = {name: [r["message"] for r in rows if r["case"] == name] for name in "ABCDEF"}
    require(cases["A"][1]["task_id"] is None, "rejected start")
    require(cases["B"][0] == cases["B"][1] and cases["B"][-1]["attempts"] == 1, "duplicate")
    require(cases["C"][-1]["stop"] == "UNCONFIRMED", "timeout")
    require(cases["D"][-1]["authority"] == "NONE", "return")
    require(cases["E"][0]["result"]["autonomous_success"] is False, "outcome")
    require(cases["F"][1]["control_generation"] < cases["F"][0]["control_generation"], "stale")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=PORTS)
    parser.add_argument("--case", choices=list("ABCDEF"))
    args = parser.parse_args()
    rows = list(examples())
    check(rows)
    if args.part or args.case:
        selected = [r for r in rows if r["kind"] in PORTS[args.part or "core"]
                    and (not args.case or r["case"] == args.case)]
        if not selected:
            parser.error("No example for that port in this case")
        for row in selected:
            print(json.dumps(row, sort_keys=True))
    else:
        print(f"OK: 6 synthetic scenarios, {len(rows)} messages. No runtime tested.")
