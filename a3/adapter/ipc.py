"""Local, private pipe protocol for fixed-pose T07 diagnostics only.

No addresses, dynamic imports, arbitrary setpoints or pickled objects on the wire.
The simulator is the single writer. Its one deferred slot needs an independent
commit and is destroyed by HALT. Neither this lab nor its proof arms the UI.
"""
import json
from queue import Queue, Empty
from threading import Thread
from time import perf_counter as now

from a3.core.guards import text_id

DOMAIN = "windows.same-host.qpc"
VERSION = "isaac-ipc-rest/1"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def send(pipe, message):
    encoded = json.dumps(message, allow_nan=False, separators=(",", ":")).encode("ascii")
    require(len(encoded) < 262144, "MESSAGE_SIZE")
    pipe.write(encoded + b"\n")
    pipe.flush()


class Inbox:
    """Do not block the Runtime watchdog on a partial or lost response."""
    def __init__(self, stream):
        self.queue = Queue(32)
        self.thread = Thread(target=self.read, args=(stream,), daemon=True)
        self.thread.start()

    def read(self, stream):
        try:
            while True:
                raw = stream.readline(262144)
                if not raw.endswith(b"\n"):
                    break
                row = json.loads(raw)
                if not isinstance(row, dict):
                    break
                self.queue.put(row)
        except (OSError, ValueError):
            pass
        finally:
            self.queue.put(None)

    def get(self, timeout=3):
        try:
            row = self.queue.get(timeout=timeout)
        except Empty:
            if timeout == 0:
                return None
            raise TimeoutError("IPC_TIMEOUT")
        if row is None:
            raise ConnectionError("PIPE_CLOSED")
        return row


def bounds(pings):
    # b is a peer timestamp between local send a and receipt c, on the
    # same Windows performance counter. Intersect all bounds on peer-local.
    require(len(pings) >= 8 and all(0 <= a <= b <= c for a,b,c in pings), "CLOCK_DOMAIN")
    low = max(b-c for a,b,c in pings)
    high = min(b-a for a,b,c in pings)
    require(max(-low, high) <= .002, "CLOCK_UNCERTAINTY")
    return dict(low_s=low, high_s=high, offset_s=(low+high)/2,
                error_s=max(-low, high), probes=pings)


def proof_time(samples, halt, received, error):
    # Absolute timestamps need the conservative QPC error. All sample
    # differences and the Runtime's accepted -> confirmed use one clock each.
    return bool(samples and 0 <= error <= .002 and
                samples[0]["wall_s"]-error >= halt["accepted_at"] and
                samples[-1]["wall_s"]+error <= received and
                received-halt["accepted_at"] <= 1.)


class ProbeGate:
    def __init__(self, port, plan):
        self.port = port
        self.plan = tuple(plan)
        self.seen = set()
        self.trials = {}
        self.grants = set()
        self.pending = None

    def check(self, msg, t):
        p = self.port
        if any(msg.get(k) != p.caps[k] for k in
               ("source", "schema_version", "profile_version", "device_session", "clock_domain")):
            return "IDENTITY"
        if not all(text_id(msg.get(k)) for k in ("command_id", "task_id", "authorization_id", "trial_id")):
            return "MISSING_ID"
        if msg["command_id"] in self.seen:
            return "DUPLICATE"
        if type(msg.get("control_generation")) is not int or msg["control_generation"] != p.generation:
            return "OLD_GENERATION"
        if msg["authorization_id"] in self.grants:
            return "REUSED_GRANT"
        if msg["operation"] != "STEP" or len(p.dispatches) >= len(self.plan):
            return "NOT_ARMED"
        if (msg.get("side"),msg.get("pose")) != self.plan[len(p.dispatches)]:
            return "UNREGISTERED_POSE"
        if not p.confirmed or not p.locked or msg.get("proof_id") != p.confirmed:
            return "NO_PROOF"
        if msg["task_id"] in self.trials or msg["trial_id"] in self.trials.values():
            return "TRIAL_REUSE"
        if not (p.window and p.window[-1]["wall_s"] == msg.get("sample_s")
                and 0 <= t-msg["sample_s"] <= .998):
            return "EXPIRED"
        return None

    def step(self, msg, execute, follow=None):
        p = self.port
        received = now()
        issue = self.check(msg, received)
        if issue:
            return dict(reject=issue, count=len(p.dispatches))
        cmd = msg["command_id"]
        require(follow == dict(msg, command_id="cancel-"+cmd, operation="DEFERRED_STEP"), "BAD_FOLLOW")
        self.trials[msg["task_id"]] = msg["trial_id"]
        self.seen.add(cmd)
        self.grants.add(msg["authorization_id"])
        p.arm_trial(msg["proof_id"], cmd)
        action = dict(msg, received=received, generation=p.generation)
        p.dispatch_one(lambda: execute(action))
        # The second step is only eligible if the core explicitly continues.
        self.pending = follow
        p.queue.append(self.pending["command_id"])
        self.seen.add(self.pending["command_id"])
        return dict(action=action, queued=self.pending["command_id"], count=len(p.dispatches))

    def advance(self, command, execute):
        p, pending = self.port, self.pending
        require(pending and not p.locked and list(p.queue) == [pending["command_id"]]
                and pending["control_generation"] == p.generation
                and 0 <= now()-pending["sample_s"] <= .998
                and command == dict(operation="CONTINUE_STEP", command_id=pending["command_id"],
                                    authorization_id=pending["authorization_id"],
                                    control_generation=p.generation), "NO_PENDING_STEP")
        self.pending = None
        action = dict(pending, received=now(), generation=p.generation)
        p.dispatch_one(lambda: execute(action))
        return action

    def disconnect(self):
        p = self.port
        previously_live = not p.locked
        p.locked = True
        p.confirmed = self.pending = None
        p.queue.clear()
        if previously_live:
            p.stop_drive(dict(stop_request_id="local-disconnect"))

    def halt(self, order):
        self.port.send(order)
        self.pending = None
