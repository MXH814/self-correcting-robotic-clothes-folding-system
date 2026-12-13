"""Emit one joinable, self-contained fixture trace for both integration partners."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

from .demo import Lab, require
from .guards import SCHEMA


def export():
    with Lab("B") as x:
        feedback = []
        poll = x.a.poll

        def capture(timeout_ms):
            records = poll(timeout_ms)
            feedback.extend(deepcopy(records))
            return records

        x.a.poll = capture
        req = x.start()
        duplicate = x.submit(req)
        x.wait("COMPLETED")
        log = x.record()["events"]
        order = next(o for o in x.a.executed if o["operation"] == "RECOVERY")
        task = order["task_id"]
        request = dict(req, schema_version=SCHEMA, source="synthetic")

        def select(kind):
            return next(e for e in log if e["event"] == kind)

        first = select("VALIDATION_ACCEPTED")
        result = dict(schema_version=SCHEMA, source="synthetic", evaluation_eligible=False,
                      scope="ordered excerpts; intermediate heartbeat and clear windows omitted",
                      capabilities=x.a.capabilities(), intent=request, receipt=x.inputs[0]["receipt"],
                      retry=duplicate, accepted=first, task_id=task, messages=[])
        rows = result["messages"]

        def emit(kind, msg):
            require(msg["task_id"] == task, "trace task mismatch")
            rows.append(dict(kind=kind, message=msg))

        def pair(op, event, **fields):
            call = next(o for o in x.a.sent if o["task_id"] == task and o["operation"] == op
                        and all(o.get(k) == v for k, v in fields.items()))
            emit("order", call)
            emit("feedback", next(m for m in feedback if m["command_id"] == call["command_id"]
                                  and m["event"] == event))

        emit("view", next(v for v in x.views if v["state"] == "RUNNING"))
        pair("OBSERVE", "OBSERVATION", purpose="MONITOR")
        emit("event", select("FINDING"))
        pair("HALT", "HALT_ACK")
        emit("feedback", next(m for m in feedback if m["event"] == "REST_SAMPLES"))
        pair("OBSERVE", "OBSERVATION", purpose="PREFLIGHT")
        emit("event", next(e for e in log if e["event"] == "FINDING"
                           and e["details"]["decision_id"] == order["decision_id"]))
        emit("event", select("ORDER_ACCEPTED"))
        emit("event", select("DISPATCH_PREPARED"))
        pair("RECOVERY", "SEGMENT_FINISHED")
        emit("view", next(v for v in x.views if v["reason_code"] == "HOLD_CHECK_PENDING"))
        emit("event", select("RECOVERY_VERIFIED"))
        emit("view", x.view())
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    trace = export()
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(trace, f, indent=2, allow_nan=False)
        f.write("\n")
    print(trace["task_id"], len(trace["messages"]), "messages")
