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
        self.e = Engine(self.gate, clock=self.clock, inline=True)
        self.step(3)

    def inject(self, obs, purpose):
        if self.case == "B" and not self.a.executed and purpose in ("MONITOR", "PREFLIGHT"):
            obs.update(embedding=[.99], deviation_clear=False)
        if self.case == "C" and purpose == "MONITOR":
            obs.pop("embedding")
            obs["input_error"] = "MODEL_OR_CALIBRATION_UNAVAILABLE"
            self.a.auto_rest = False
        if self.case == "D" and purpose == "RETURN" and self.a.adjustments == 1:
            obs["inside_workspace"] = False


def scenario(case):
    with Bench(case) as x:
        x.command("START", prepared=False, profile_version="shirt-1")
        require(x.view()["task_id"] is None, "allocated on failed start")
        x.start()
        if case == "F":
            x.until(lambda _: x.gate.pending is not None)
            old = deepcopy(x.gate.pending)
            x.gate.send(old)
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            x.gate.send(dict(old, command_id="old"))
            x.command("RESUME")
            x.until(lambda v: v["reason_code"] == "STAGE_MISMATCH")
            require(x.view()["state"] == "PAUSED", "unsafe resume")
            x.command("TERMINATE")
            x.wait("TERMINATED", "CONFIRMED")
        elif case == "C":
            x.wait("WAITING_ASSISTANCE", "STOPPING")
            x.wait("FAILED", "UNCONFIRMED")
            require(not x.a.executed and not x.view()["allowed"], "missing input unlocked")
        else:
            if case == "B":
                x.until(lambda _: len(x.a.executed) == 1)
                x.gate.send(x.a.executed[0])
            if case == "D":
                x.help()
                x.adjust()
                x.command("RETURN")
                x.wait("WAITING_ASSISTANCE", "CONFIRMED")
                require(x.view()["authority"] == "NONE", "manual retained")
                x.adjust()
                x.command("RETURN")
                x.wait("RUNNING")
            x.wait("COMPLETED", "CONFIRMED")
        require(len(x.gate.trials) == 1, x.gate.trials)
        return dict(source="synthetic", evaluation_eligible=False, case=case,
                    trials=x.gate.trials, transitions=x.views, orders=x.a.sent, audit=x.gate.audit,
                    feedback=x.feedback,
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
    for case in "ABCDF":
        data = scenario(case)
        (out / (case+".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
        print(case, data["final"]["state"], data["operations"])


if __name__ == "__main__":
    main()
