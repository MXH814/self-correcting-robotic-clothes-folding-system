"""The real Runtime's stop path on the core side of the local IPC experiment."""
import json
import os
from pathlib import Path
import sys
from time import perf_counter as clock, sleep
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from a3.adapter.ipc import DOMAIN, VERSION, Inbox, bounds, proof_time, require, send
from a3.core.assembly import capability_id
from a3.core.detectors import fixture_detector
from a3.core.guards import Profile
from a3.core.ledger import Ledger
from a3.core.runtime import Runtime
from a3.core.state import Task


def write(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, allow_nan=False)


class CorePort:
    def __init__(self, inbox, caps):
        self.inbox = inbox
        self.caps = caps
        self.ack = None

    def capabilities(self):
        return self.caps.copy()

    def send(self, order):
        require(order["operation"]=="HALT", "STOP_ONLY")
        self.order = order
        self.ack = None
        send(sys.stdout.buffer, order)

    def poll(self, timeout_ms=0):
        msg = self.inbox.get(0)
        if msg is None:
            return []
        require(all(msg[k] == self.order[k] for k in ("source","device_session","schema_version",
                    "task_id","control_generation","command_id")), "FOREIGN_FEEDBACK")
        if msg["event"] == "HALT_ACK":
            self.ack = msg["stop_request_id"]
        if msg["event"] == "REST_SAMPLES":
            require(self.ack == self.order["stop_request_id"], "MISSING_ACK")
            require(proof_time(msg["samples"], self.order, clock(), self.error), "UNBOUND_TIME")
        return [msg]


def main(out):
    inbox = Inbox(sys.stdin.buffer.raw)
    hello = inbox.get()
    caps = hello["caps"]
    require(os.getpid() != hello["pid"] and caps["adapter_version"] == VERSION
            and caps["clock_domain"] == DOMAIN and caps["source"] == "simulation"
            and caps["mode"] == "isolated_stop_lab" and capability_id(caps) == hello["digest"],
            "WRONG_PEER")
    port = CorePort(inbox,caps)
    ledger = Ledger()
    for i, step in enumerate([None]+[(s,p) for s in ("left","right") for p in ("close","open")]*2):
        probes = []
        for _ in range(12):
            a = clock()
            send(sys.stdout.buffer, dict(type="ping"))
            probes.append((a, inbox.get()["stamp"], clock()))
        sync = bounds(probes)
        port.error = sync["error_s"]
        if not i:
            # No detector calls or automatic plans. Only the Runtime HALT path.
            core = Runtime(port, caps, Profile(), fixture_detector(), clock, None, ledger, "simulation", 0)
            label = "00-boot"
        else:
            side,pose = step
            label = "%02d-%s-%s"%(i,side,pose)
            core.t = Task(task_id=uuid4().hex,owner="ipc-lab",state="RUNNING",authority="AUTO")
            msg = core._order("STEP", side=side, pose=pose, trial_id=uuid4().hex, clock_domain=DOMAIN,
                              authorization_id=uuid4().hex, proof_id=core.proof, sample_s=core.proof_at)
            deferred = dict(msg, command_id="cancel-"+msg["command_id"], operation="DEFERRED_STEP")
            send(sys.stdout.buffer, dict(first=msg, follow=deferred))
            receipt = inbox.get()
            require(receipt["action"]["command_id"]==msg["command_id"] and receipt["count"]==i
                    and receipt["queued"]==deferred["command_id"], "MISSING_EXECUTION")
            core.last_command = msg["command_id"]
            core._pause("IPC_PAUSE")
        record = dict(label=label, sync=sync, messages=[], order=port.order)
        while core.halt:
            for item in port.poll():
                t = clock()
                core.feedback(item)
                record["messages"].append(dict(received=t, accepted_end=clock(), stop=core.stop, message=item))
            core.watchdog()
            if core.halt:
                sleep(.0005)
        record.update(stop=core.stop, proof=core.proof, state=core.t.state, authority=core.t.authority)
        write(out/("core-%02d.json"%i),record)
        require(core.stop=="CONFIRMED" and core.proof==port.order["stop_request_id"]
                and record["messages"][-1]["accepted_end"] <= port.order["accepted_at"]+1,
                "STOP_TIMEOUT")
        if i:
            send(sys.stdout.buffer, msg)
            send(sys.stdout.buffer, dict(msg, command_id=uuid4().hex))
            rejected = inbox.get()["rejected"]
            require(rejected==[dict(reject=r,count=i) for r in ("DUPLICATE","OLD_GENERATION")],
                    "DISPATCH_AFTER_HALT")
            core._transition("TERMINATED","END_OF_PROBE")
            core.log("TRIAL_ENDED")
    write(out/"events.json", [json.loads(r[0]) for r in ledger.db.execute("SELECT body FROM events ORDER BY cursor")])
    ledger.close()
    send(sys.stdout.buffer, dict(type="done"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
