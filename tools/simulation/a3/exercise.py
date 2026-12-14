"""Offline integration harness. Run from repo root with python -m tools.simulation.a3.exercise."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

from a3.adapter import create_adapter
from a3.core.demo import Lab, require
from a3.core.engine import Engine
from a3.core.fixtures import FakeAdapter, FakeClock, HOUSEHOLD
from a3.core.guards import Profile, rest_error
from a3.core.state import Budget
from a3.run import SYNTHETIC_ADAPTER_PROFILE

CASES = (*"ABCDEF", "F-mismatch")


class Bench(Lab):
    def __init__(self, case="A"):
        self.clock, self.case = FakeClock(), case
        self.a = FakeAdapter(self.clock)
        self.a.mutate_observation = self.inject
        self.gate = create_adapter(dict(mode="synthetic", clock=self.clock, sink=self.a))

        self.feedback = []
        poll = self.gate.poll

        def record_poll(timeout_ms=0):
            batch = poll(timeout_ms)
            self.feedback.extend(deepcopy([m for m in batch if m["event"] != "HEARTBEAT"]))
            return batch

        self.gate.poll = record_poll
        self.user = HOUSEHOLD.copy()
        self.inputs, self.views, self._previous = [], [], None
        self.e = Engine(self.gate, clock=self.clock, inline=True, profile=SYNTHETIC_ADAPTER_PROFILE)
        self.step(3)

    def inject(self, obs, purpose):
        if self.case in ("B", "E") and not self.a.executed and purpose in ("MONITOR", "PREFLIGHT"):
            obs.update(embedding=[.99], deviation_clear=False)
        if self.case == "F-mismatch" and purpose == "RESUME":
            obs.update(stage="RIGHT", phase="RIGHT_SLEEVE_HOLD", expected_hold=True)
        if self.case == "C" and purpose == "MONITOR":
            obs.pop("embedding")
            obs["input_error"] = "MODEL_OR_CALIBRATION_UNAVAILABLE"
            self.a.auto_rest = False
        if self.case == "D" and purpose == "RETURN" and self.a.adjustments == 1:
            obs["inside_workspace"] = False


def pause_and_resume(x):
    x.until(lambda _: x.gate.pending is not None)
    old = deepcopy(x.gate.pending)
    x.command("PAUSE")
    paused = x.wait("PAUSED", "CONFIRMED")
    require(not x.a.executed and x.gate.pending is None, "pause leaked a pending motion")
    stop_id = x.a.sent[-1]["stop_request_id"]
    ack, proof = [m for m in x.feedback if m.get("stop_request_id") == stop_id]
    require([ack["event"], proof["event"]] == ["HALT_ACK", "REST_SAMPLES"]
            and ack["undispatched_command_id"] == proof["undispatched_command_id"] == old["command_id"]
            and proof["last_command_id"] is None and proof["queue_empty"], "missing sink cancellation evidence")
    check = dict(cancelled=old, ack=ack, proof=proof, paused=paused,
                 executed_at_pause=len(x.a.executed), pending_at_pause=x.gate.pending)

    # Retry after the barrier, then give the sink a chance to dispatch before RESUME.
    x.gate.send(old)
    x.gate.send(dict(old, command_id="old"))
    x.a._feedback.append(x.a.make_feedback(old, "SEGMENT_FINISHED", queue_empty=True, segment_active=False))
    x.step()
    require([a["reason"] for a in x.gate.audit if a["kind"] == "REJECT"] == ["DUPLICATE", "OLD_GENERATION"],
            "unexpected retry disposition")
    require(not x.a.executed and x.gate.pending is None and x.view()["state"] == "PAUSED", "retry dispatched")
    require(any(e["event"] == "OLD_GENERATION" and e["details"].get("received_id") == old["command_id"]
                for e in x.record()["events"]), "late completion accepted")
    check.update(executed_after_retries=len(x.a.executed), pending_after_retries=x.gate.pending)

    start = len(x.feedback)
    x.command("RESUME")
    if x.case == "F-mismatch":
        x.until(lambda v: v["reason_code"] == "STAGE_MISMATCH")
        x.step(5)
        v = x.view()
        require(v["state"] == "PAUSED" and v["reason_code"] == "STAGE_MISMATCH"
                and v["authority"] == "NONE" and v["stop"] == "CONFIRMED"
                and not x.a.executed and x.gate.pending is None, "unsafe resume")
        check["resume_observation"] = next(m for m in x.feedback[start:] if m["event"] == "OBSERVATION")
    else:
        x.wait("RUNNING")
        x.until(lambda _: bool(x.a.executed))
        new = x.a.executed[0]
        frame = next(m for m in x.feedback[start:] if m["event"] == "OBSERVATION"
                     and m["observation"]["observation_id"] == new["observation_id"])
        require(new["task_id"] == old["task_id"] == frame["task_id"]
                and new["stage"] == old["stage"] == frame["observation"]["stage"] == "LEFT"
                and new["control_generation"] == frame["control_generation"] == x.view()["control_generation"]
                and new["control_generation"] > old["control_generation"]
                and new["capture_wall_monotonic_s"] == frame["observation"]["capture_wall_monotonic_s"]
                and new["capture_wall_monotonic_s"] > paused["last_confirmed_at"]
                and all(new[k] and new[k] != old[k] for k in
                        ("command_id", "authorization_id", "decision_id", "observation_id")), "resume reused old authority")
        check.update(dispatched=new, dispatch_observation=frame)
        x.command("TERMINATE")
        x.wait("TERMINATED", "CONFIRMED")
        require(x.a.executed == [new] and x.gate.pending is None, "unexpected dispatch")
    return check


def scenario(case):
    with Bench(case) as x:
        x.command("START", prepared=False, profile_version="shirt-1")
        require(x.view()["task_id"] is None, "allocated on failed start")
        x.start()
        check = {}
        if case in ("F", "F-mismatch"):
            check = pause_and_resume(x)
        elif case == "C":
            x.wait("WAITING_ASSISTANCE", "STOPPING")
            x.wait("FAILED", "UNCONFIRMED")
            require(not x.a.executed and not x.view()["allowed"], "missing input unlocked")
        else:
            if case == "B":
                x.until(lambda _: len(x.a.executed) == 1)
                x.gate.send(x.a.executed[0])
            if case == "E":
                x.until(lambda v: v["result"]["local_recovery"] == "HELD")
            if case in ("D", "E"):
                x.help()
                x.adjust()
                x.command("RETURN")
                if case == "D":
                    x.wait("WAITING_ASSISTANCE", "CONFIRMED")
                    require(x.view()["authority"] == "NONE", "manual retained")
                    x.adjust()
                    x.command("RETURN")
                x.wait("RUNNING")
            x.wait("COMPLETED", "CONFIRMED")
            if case == "E":
                result = x.view()["result"]
                require(result["quality"] == "NOT_ASSESSED" and result["autonomous_success"] is False
                        and result["manual"], "assisted result counted as autonomous")
        require(len(x.gate.trials) == 1, x.gate.trials)
        return dict(source="synthetic", evaluation_eligible=False, case=case,
                    trials=x.gate.trials, transitions=x.views, orders=x.a.sent, audit=x.gate.audit,
                    feedback=x.feedback, resume_check=check,
                    operations=[o["operation"] for o in x.a.executed], final=x.view())


def stops():
    rows = {}
    for fault in ("complete", "motion", "queued", "stale", "ack_only", "active", "missing"):
        clock = FakeClock()
        a = FakeAdapter(clock)
        gate = create_adapter(dict(mode="synthetic", clock=clock, sink=a))
        order = dict(schema_version="folding-a3/1", source="synthetic", device_session=a.device,
                     task_id=None, sequence_no=1, control_generation=1, operation="HALT", command_id="stop",
                     stop_request_id="s1", accepted_at=clock(), last_command_id=None, profile_version="shirt-1")

        def corrupt(m):
            if fault == "motion":
                m["samples"][-1]["velocities"]["joint"] = .011
            if fault == "queued":
                m["queue_empty"] = False
            if fault == "active":
                m["segment_active"] = True
            if fault == "stale":
                m["samples"][0]["wall_s"] -= .25
            if fault == "missing":
                del m["samples"][2]["velocities"]["gripper"]

        a.mutate_proof = corrupt
        a.auto_rest = fault != "ack_only"
        gate.send(order)
        clock.advance(.11)
        feedback = gate.poll(0)
        proof = next((m for m in feedback if m["event"] == "REST_SAMPLES"), None)
        issue = rest_error(proof, order, a.caps, clock()) if proof else "ACK_ONLY"
        require(bool(gate.proof) == (fault == "complete"), fault)
        rows[fault] = dict(order=order, feedback=feedback, received_s=clock(), issue=issue)
    return rows


def billing():
    b = Budget(Profile(hourly_usd=360.))
    b.start = 0.
    first = b.reserve("one", 1., 0.)
    duplicate = b.reserve("one", 1., 0.)
    rows = [dict(t=i/4, estimated_usd=b.cost(i/4)) for i in range(12)]
    second = b.reserve("two", 1., 1.)
    b.finish(2.75)
    try:
        Profile(hourly_usd=None)
    except ValueError:
        missing = "REJECTED"
    else:
        missing = "ACCEPTED"
    return dict(first=first, duplicate=duplicate, over_cap_reservation=second, missing_price=missing,
                samples=rows, terminal_usd=b.cost(10), cap=b.profile.cap_usd, actual_invoice=None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out
    out.mkdir(parents=True)
    for name, data in [("stops", stops()), ("budget", billing()),
                       ("capabilities", create_adapter({"mode":"isolated_simulation"}).capabilities())]:
        (out / (name+".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
    for case in CASES:
        data = scenario(case)
        (out / (case+".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
        print(case, data["final"]["state"], data["operations"])


if __name__ == "__main__":
    main()
