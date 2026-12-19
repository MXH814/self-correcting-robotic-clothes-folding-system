"""Explicit transport selection. An unconfigured Isaac probe remains locked."""
from collections import deque
from copy import deepcopy
from threading import RLock
from time import monotonic
from uuid import uuid4

from a3.core.fixtures import FakeAdapter
from a3.core.guards import SCHEMA, Profile, fresh, observation_error, proposal_error, rest_error, scene_error, text_id


def create_adapter(config):
    if not isinstance(config, dict):
        raise ValueError("EXPLICIT_MODE_REQUIRED")
    mode = config.get("mode")
    if mode == "isolated_simulation":
        if config.get("transport") == "isaac-fold/1":
            from .fold import Link
            return Link(config["pipe"])
        if config.get("transport") == "isaac-sleeve/1":
            from .sleeve import Link
            return Link(config["pipe"])
        return LockedIsaac()
    if mode != "synthetic":
        raise ValueError("EXPLICIT_MODE_REQUIRED")
    clock = config.get("clock", monotonic)
    return Gate(clock, config.get("sink") or FakeAdapter(clock))


class LockedIsaac:
    """Capability negotiation only. No RPC to the offline diagnostic process."""
    def __init__(self):
        self.session = uuid4().hex
        self.acks = deque(maxlen=256)
        self.sequence = 0

    def capabilities(self):
        return dict(schema_version=SCHEMA, source="simulation", mode="isolated_simulation",
                    profile_version="shirt-1", device_session=self.session, adapter_version="isaac-probe/1",
                    clock_domain="isaac-process-only", clock_comparable=False, can_measure_rest=False,
                    queue_visible=False, generation_barrier=False, operations=["HALT"],
                    channels={"joint_max": "rad/s"}, stages=[], adjustments=[], phase_rules={})

    def send(self, order):
        if (order.get("operation") != "HALT" or order.get("device_session") != self.session
                or order.get("source") != "simulation" or order.get("schema_version") != SCHEMA):
            raise ValueError("UNSUPPORTED_EVIDENCE")
        self.sequence += 1
        self.acks.append(dict(event="HALT_ACK", source="simulation", schema_version=SCHEMA,
                              sequence_no=self.sequence, device_session=self.session, device_sim_s=None,
                              scope="local_lock_only", **{k: order[k] for k in
                              ("task_id", "control_generation", "command_id", "stop_request_id")}))

    def poll(self, timeout_ms=0):
        result = list(self.acks)
        self.acks.clear()
        return result


class Gate:
    """Single trusted Engine, one-slot mailbox. No scene names or policy in this layer."""
    def __init__(self, clock, sink):
        self.clock, self.sink = clock, sink
        self.caps = sink.capabilities()
        if self.caps["source"] != "synthetic":
            raise ValueError("SYNTHETIC_SINK_REQUIRED")
        self.sink_caps = deepcopy(self.caps)
        self.caps.update(adapter_version="zhang-gate/2")
        self.lock = RLock()
        self.audit, self.trials = [], {}
        self.seen, self.grants, self.recoveries = set(), set(), set()
        self.seq = self.generation = -1
        self.pending = self.active = self.halt = self.observed = self.proof = None
        self.read = None
        self.task = self.last = None
        self.require_proof = True
        self.closed = self.offline = False
        self.ack = None
        self.buffer = deque()
        self.last_poll = clock()

    def capabilities(self):
        return deepcopy(self.caps)

    def log(self, kind, o, **extra):
        self.audit.append(dict(kind=kind, wall_s=self.clock(), trial_id=self.trials.get(o.get("task_id")),
                               **{k: o.get(k) for k in ("task_id", "control_generation", "command_id",
                                                       "sequence_no", "operation")}, **extra))

    def reject(self, o, why, notify=True):
        self.log("REJECT", o, reason=why)
        if notify:
            self.buffer.append(self.sink.make_feedback(o, "REJECTED", reason_code=why))

    def revoke(self):
        for item in (self.pending, self.active):
            if item:
                self.log("REVOKE", item)
        self.pending = self.active = self.observed = self.proof = None
        self.read = None
        self.require_proof = True

    def disconnect(self):
        self.revoke()
        self.offline = True
        self.halt = self.ack = None
        self.buffer.clear()

    def send(self, order):
        with self.lock:
            o = deepcopy(order)
            if not isinstance(o, dict) or any(o.get(k) != self.caps[k] for k in
                                               ("source", "schema_version", "device_session")):
                raise ValueError("FOREIGN_ORDER")
            if (not text_id(o.get("command_id")) or type(o.get("sequence_no")) is not int
                    or type(o.get("control_generation")) is not int or "task_id" not in o):
                raise ValueError("INVALID_IDENTITY")
            op, cmd, gen = o.get("operation"), o["command_id"], o["control_generation"]
            self.log("RECEIVE", o)
            if self.closed or not self.sink.connected:
                self.disconnect()
                raise ConnectionError("OFFLINE")
            if self.offline and (op != "HALT" or gen <= self.generation
                                 or self.sink.capabilities() != self.sink_caps):
                raise ConnectionError("RECHECK_REQUIRED")
            if cmd in self.seen:
                return self.reject(o, "DUPLICATE", False)
            self.seen.add(cmd)
            if gen < self.generation:
                return self.reject(o, "OLD_GENERATION", False)
            if o["sequence_no"] <= self.seq and op != "HALT":
                return self.reject(o, "OUT_OF_ORDER")
            self.seq = max(o["sequence_no"], self.seq)
            if op == "HALT":
                self.revoke()
                self.ack = None
                self.generation, self.halt = gen, o
                self.sink.send(o)
                # The only writer is Engine. A new barrier permits sampling
                # after recheck, never resumption of the previous command.
                self.last_poll = self.clock()
                self.offline = False
                return
            if gen != self.generation or o.get("profile_version") != self.caps["profile_version"]:
                return self.reject(o, "VERSION_OR_GENERATION")
            if self.halt or self.pending or self.active or self.read or (self.require_proof and not self.proof):
                return self.reject(o, "BARRIER_OR_BUSY")
            if op == "OBSERVE":
                purpose, tid = o.get("purpose"), o["task_id"]
                if purpose == "START" and tid is None and self.proof:
                    self.task = None
                elif (not text_id(tid) or purpose not in ("RESUME", "MONITOR", "PREFLIGHT", "VERIFY",
                                                         "ADJUST", "RETURN") or self.task not in (None, tid)):
                    return self.reject(o, "TASK_OR_PURPOSE")
                else:
                    self.task = tid
                    self.trials.setdefault(tid, uuid4().hex)
                self.observed = None
                self.read = cmd
                self.sink.send(o)
                return
            issue = self.check(o)
            if issue:
                return self.reject(o, issue)
            self.pending = o

    def check(self, o):
        if self.closed or not self.sink.connected or self.halt or self.active:
            return "BARRIER_OR_BUSY"
        if not self.task or o["task_id"] != self.task or o["control_generation"] != self.generation:
            return "TASK_OR_GENERATION"
        t, auth, op = self.clock(), o.get("authorization_id"), o.get("operation")
        allowed = {"command_id", "control_generation", "task_id", "sequence_no", "source",
                   "schema_version", "device_session", "operation", "profile_version", "stage",
                   "observation_id", "decision_id", "clock_domain", "phase", "proposal_ref",
                   "capture_wall_monotonic_s", "valid_until_wall_s", "authorization_id",
                   "proof_id", "duration_sim_s", "max_wall_s"}
        if op == "RECOVERY":
            allowed.update(("attempt", "recovery_request_id", "policy", "conditional_full_task_success"))
            attempt = o.get("attempt")
            if o.get("policy") != "fixed_diagnostic" or type(attempt) is not int or attempt != 1:
                return "UNSUPPORTED_RECOVERY"
        if op == "ADJUST":
            allowed.add("adjustment_id")
        if not o.keys() <= allowed:
            return "UNKNOWN_FIELD"
        if not text_id(auth) or auth in self.grants or not text_id(o.get("decision_id")):
            return "INVALID_AUTHORIZATION"
        if op == "RECOVERY" and (not text_id(o.get("recovery_request_id"))
                                 or o["recovery_request_id"] in self.recoveries):
            return "INVALID_RECOVERY"
        if op not in ("NORMAL", "ADJUST", "RECOVERY") or op not in self.caps["operations"]:
            return "UNSUPPORTED_OPERATION"
        if self.require_proof and (not self.proof or not fresh(self.proof[1], t)):
            return "REST_EXPIRED"
        if o.get("proof_id") != (self.proof[0] if self.proof else None):
            return "PROOF_MISMATCH"
        obs = self.observed
        if (not obs or observation_error(obs, self.caps, t) or obs.get("input_error")
                or scene_error(obs, Profile())):
            return "NO_FRESH_OBSERVATION"
        if any(o.get(k) != obs[k] for k in ("observation_id", "phase", "stage", "profile_version",
                                            "clock_domain", "capture_wall_monotonic_s")):
            return "OBSERVATION_MISMATCH"
        expiry = o.get("valid_until_wall_s")
        if type(expiry) not in (float, int) or not t <= expiry <= obs["capture_wall_monotonic_s"]+1:
            return "EXPIRED"
        p = obs.get("proposal")
        if (proposal_error(p, op, obs, self.caps, Profile()) or any(
                o.get(k) != p.get(k) for k in ("proposal_ref", "duration_sim_s", "max_wall_s", "adjustment_id"))
                or op == "ADJUST" and o.get("adjustment_id") not in self.caps["adjustments"]):
            return "TARGET_MISMATCH"

    def poll(self, timeout_ms=0):
        with self.lock:
            now = self.clock()
            if self.closed or self.offline or not self.sink.connected or now-self.last_poll > 1:
                self.disconnect()
                raise ConnectionError("RECHECK_REQUIRED")
            self.last_poll = now
            # Read faults before committing the mailbox to the software sink.
            try:
                batch = self.sink.poll(0)
                if not isinstance(batch, list) or len(batch) > 256 or any(
                        not isinstance(m, dict) or m.get("event") == "FAULT" for m in batch):
                    raise ConnectionError("SINK_FAULT")
            except Exception:
                self.disconnect()
                raise
            if self.pending:
                o, self.pending = self.pending, None
                issue = self.check(o)
                if issue:
                    self.reject(o, issue)
                else:
                    count = len(self.sink.executed)
                    self.sink.send(o)
                    if len(self.sink.executed) != count + 1:
                        self.revoke()
                        raise ConnectionError("SINK_DID_NOT_ACCEPT")
                    self.grants.add(o["authorization_id"])
                    if o["operation"] == "RECOVERY":
                        self.recoveries.add(o["recovery_request_id"])
                    self.last, self.active = o["command_id"], o
                    self.proof = self.observed = None
                    self.require_proof = False
                    self.log("DISPATCH_SYNTHETIC", o)
            for m in batch:
                if (type(m.get("control_generation")) is int and m["control_generation"] == self.generation
                        and all(m.get(k) == self.caps[k] for k in ("device_session", "source", "schema_version"))):
                    cmd, event = m["command_id"], m["event"]
                    if (event in ("HALT_ACK", "REST_SAMPLES") and self.halt
                            and all(m.get(k) == self.halt[k] for k in ("task_id", "command_id", "stop_request_id"))):
                        if event == "HALT_ACK" and self.ack is None:
                            self.ack = deepcopy(m)
                        elif (event == "REST_SAMPLES" and self.ack and self.last == m.get("last_command_id")
                              and m.get("undispatched_command_id") == self.ack.get("undispatched_command_id")
                              and not rest_error(m, self.halt, self.caps, self.clock())):
                            self.proof = m["stop_request_id"], m["samples"][-1]["wall_s"]
                            self.halt = self.ack = None
                    elif (event == "OBSERVATION" and not self.halt and m["task_id"] == self.task
                          and cmd == self.read):
                        self.read = None
                        self.observed = deepcopy(m["observation"])
                    elif event == "SEGMENT_FINISHED" and self.active and cmd == self.last:
                        self.log("FINISH", self.active)
                        self.active = None
                self.buffer.append(m)
            return [self.buffer.popleft() for _ in range(min(256, len(self.buffer)))]

    def close(self):
        with self.lock:
            self.revoke()
            self.closed = True
