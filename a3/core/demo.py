"""End-to-end software fixtures. Never open the gateway or a simulator."""
from copy import deepcopy

from .engine import Engine
from .fixtures import FakeAdapter, FakeClock, HOUSEHOLD, intent


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


class Lab:
    """Advance a real Engine through one scenario using a controllable clock."""

    def __init__(self, case="A", *, inline=True, db=":memory:", **options):
        self.clock, self.case = FakeClock(), case
        self.a = FakeAdapter(self.clock, "B" if case == "E" else case)
        self.user = HOUSEHOLD.copy()
        self.e = Engine(self.a, db=db, clock=self.clock, inline=inline, **options)
        self.inputs, self.views = [], []
        self._previous = None
        self.step(3)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.e.close()

    def view(self):
        return self.e.snapshot(self.user)["view"]

    def step(self, n=1, dt=.05, keepalive=True):
        for _ in range(n):
            self.clock.advance(dt)
            if keepalive:
                self.e.heartbeat(self.user)
            self.e.tick()
            view = self.view()
            key = tuple(view[k] for k in ("state", "stop", "authority", "reason_code", "attempts"))
            if key != self._previous:
                self.views.append(view)
                self._previous = key

    def until(self, predicate, *, limit=120):
        for _ in range(limit):
            v = self.view()
            if predicate(v):
                return v
            self.step()
        raise AssertionError(("fixture deadline", self.case, self.view()))

    def wait(self, state, stop=None):
        return self.until(lambda v: v["state"] == state and (not stop or v["stop"] == stop))

    def submit(self, request):
        receipt = self.e.submit(request, self.user)
        self.inputs.append(dict(intent=deepcopy(request), receipt=receipt))
        return receipt

    def command(self, action, **payload):
        request = intent(self.view(), action, **payload)
        require(self.submit(request)["disposition"] == "QUEUED", self.inputs[-1])
        self.step()
        return request

    def start(self):
        request = self.command("START", profile_version="shirt-1", prepared=True)
        self.wait("RUNNING")
        return request

    def help(self):
        self.command("PAUSE")
        self.wait("PAUSED", "CONFIRMED")
        self.command("ASK_HELP")
        self.wait("WAITING_ASSISTANCE", "CONFIRMED")

    def adjust(self):
        self.command("TAKE_CONTROL")
        self.wait("ASSISTING")
        count = self.a.adjustments
        self.command("ADJUST", adjustment_id="realign")
        self.until(lambda v: self.a.adjustments == count+1 and "RETURN" in v["allowed"])

    def record(self):
        return self.e.record(self.user, self.view()["task_id"])


def run_case(case, *, db=":memory:"):
    if case not in tuple("ABCDEF"):
        raise ValueError("UNKNOWN_CASE")
    with Lab(case, db=db) as x:
        if case == "A":
            x.command("START", profile_version="shirt-1", prepared=False)
            require(x.view()["task_id"] is None and x.view()["reason_code"] == "PREPARATION_REQUIRED",
                    "rejected start allocated a task")
        start = x.start()
        duplicate = x.submit(start)
        require(duplicate["disposition"] == "DUPLICATE" and
                duplicate["original"]["task_id"] == x.view()["task_id"], duplicate)
        if case == "B":
            x.until(lambda v: len(x.a.executed) == 1)
            x.a.send(x.a.executed[0])  # Exercise the double's receiving-side de-duplication.
            require(x.a.rejected == ["DUPLICATE"], "order repeated")
        if case == "C":
            pending = x.wait("WAITING_ASSISTANCE", "STOPPING")
            require(pending["allowed"] == ["TERMINATE"], "ACK unlocked controls")
            v = x.wait("FAILED", "UNCONFIRMED")
            require(not v["allowed"] and not x.a.executed, "timeout unlocked controls")
        elif case == "F":
            x.a.auto_finish = False
            x.until(lambda v: len(x.a.executed) == 1)
            old = x.a.executed[-1]
            x.command("PAUSE")
            x.a._feedback.append(x.a.make_feedback(old, "SEGMENT_FINISHED",
                                                     queue_empty=True, segment_active=False))
            x.wait("PAUSED", "CONFIRMED")
            require(len(x.a.executed) == 1 and any(
                e["event"] == "OLD_GENERATION" and e["details"].get("received_id") == old["command_id"]
                for e in x.record()["events"]), "old feedback was not rejected")
            x.command("TERMINATE")
            x.wait("TERMINATED", "CONFIRMED")
        else:
            if case in ("D", "E"):
                if case == "E":
                    x.until(lambda v: v["result"]["local_recovery"] == "HELD")
                x.help()
                x.adjust()
                x.command("RETURN")
                if case == "D":
                    v = x.wait("WAITING_ASSISTANCE", "CONFIRMED")
                    require(v["authority"] == "NONE" and "ADJUST" not in v["allowed"],
                            "failed return retained manual authority")
                    x.adjust()
                    x.command("RETURN")
                x.wait("RUNNING")
            v = x.wait("COMPLETED", "CONFIRMED")
            require(v["attempts"] == int(case in ("B", "E")), v)
            require(sum(o["operation"] == "NORMAL" for o in x.a.executed) == 3, v)
            if case in ("D", "E"):
                require(v["result"]["manual"] and v["result"]["autonomous_success"] is False, v)
        record = x.record()
        require(all(e["task_id"] == record["view"]["task_id"] for e in record["events"]),
                "task identities mixed")
        return dict(case=case, source="synthetic", evaluation_eligible=False, inputs=x.inputs,
                    transitions=x.views, record=record, operations=[
                        order["operation"] for order in x.a.executed], rejected=x.a.rejected)


def summary(trace):
    view = trace["record"]["view"]
    return dict(case=trace["case"], source=trace["source"], state=view["state"],
                stop=view["stop"], reason=view["reason_code"], attempts=view["attempts"],
                operations=trace["operations"], result=view["result"])
