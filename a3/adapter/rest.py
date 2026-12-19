"""Stop-only endpoint for an isolated single-writer PhysX stepper.

One synchronous setpoint and one fetched physics step complete an SDK segment.
Motor settling after that segment is determined exclusively by new measurements.
No timer thread, synthetic samples, detector, browser or production motion port.
"""
from collections import deque
from copy import deepcopy
from math import dist, isfinite
from uuid import uuid4

from a3.core.guards import SCHEMA, rest_error, text_id

SIDES = ("left", "right")
TIPS = ("thtip", "fftip", "mftip", "rftip", "lftip")


def channel_map(names):
    if len(names) != 2 or any(len(n) != 30 or len(set(n)) != 30 for n in names):
        raise ValueError("JOINT_PROFILE")
    units = {s+"."+n:"rad/s" for s, group in zip(SIDES,names) for n in group}
    units.update({s+"."+n+"_opening":"m/s" for s in SIDES for n in TIPS[1:]})
    return units


def measured(previous, row, names):
    """Aperture is the 3-D thumb-to-finger separation. Physics seconds for motion."""
    dt = row["sim_s"] - previous["sim_s"]
    if (not 0 < dt <= .020000001 or row["step"] != previous["step"]+1
            or not row["wall_s"] > previous["wall_s"]):
        raise ValueError("NONCONSECUTIVE_PHYSICS")
    values = {}
    for side, group in zip(SIDES,names):
        q = row[side]["q_rad_s"]
        if len(q) != len(group):
            raise ValueError("MISSING_JOINT")
        values.update({side+"."+n:v for n,v in zip(group,q)})
        before, after = (r[side]["tips_m"] for r in (previous,row))
        if any(len(tips)!=5 or any(len(p)!=3 for p in tips) for tips in (before,after)):
            raise ValueError("MISSING_TIP")
        for i, tip in enumerate(TIPS[1:],1):
            change = dist(after[0],after[i]) - dist(before[0],before[i])
            values[side+"."+tip+"_opening"] = change / dt
    if not all(isfinite(v) for v in values.values()):
        raise ValueError("NONFINITE")
    return values


class StopPort:
    """Driven serially by the owner of a dedicated, unbuffered simulation."""
    def __init__(self, names, clock, sim_clock, stop_drive):
        self.names, self.clock, self.sim_clock = names, clock, sim_clock
        self.stop_drive = stop_drive
        self.caps = dict(schema_version=SCHEMA, source="simulation", profile_version="shirt-1",
                         device_session=uuid4().hex, adapter_version="direct-physx-rest/1",
                         clock_domain="same-process.perf_counter", channels=channel_map(names),
                         queue_visible=True, generation_barrier=True, can_measure_rest=True,
                         clock_comparable=True, operations=["HALT"], adjustments=[],
                         stages=[], phase_rules={}, mode="stop_lab_only")
        self.generation = self.seq = 0
        self.messages, self.queue = deque(), deque()
        self.active = self.last = self.order = self.previous = None
        self.locked = True
        self.window, self.rows, self.dispatches = [], [], []
        self.minimum_rest_steps = 0
        self.last_heartbeat = -1.
        self.confirmed = None

    def capabilities(self):
        return deepcopy(self.caps)

    def arm_trial(self, proof, command):
        if (not self.locked or not proof or proof != self.confirmed or self.active
                or self.queue or not text_id(command) or command in self.dispatches):
            raise ValueError("NO_NEW_TRIAL_PERMIT")
        self.confirmed = None
        self.locked = False
        self.queue.append(command)

    def dispatch_one(self, apply_and_fetch):
        if self.locked or self.active or not self.queue:
            raise ValueError("DISPATCH_BLOCKED")
        self.active = self.queue.popleft()
        self.dispatches.append(self.active)
        try:
            # Synchronous callback must include physics fetch and target readback.
            if apply_and_fetch() is not True:
                raise RuntimeError("UNCONFIRMED_WRITE")
        except Exception:
            self.locked = True
            raise
        self.last, self.active = self.active, None

    def emit(self, event, **fields):
        self.seq += 1
        o = self.order
        self.messages.append(dict(event=event, sequence_no=self.seq, device_sim_s=self.sim_clock(),
            **{k:o[k] for k in ("schema_version","source","device_session","task_id",
                               "control_generation","command_id")}, **fields))

    def send(self, order):
        if (order.get("operation")!="HALT" or any(order.get(k)!=self.caps[k] for k in
                ("schema_version","device_session","source")) or
                type(order.get("control_generation")) is not int or
                order["control_generation"] <= self.generation or
                not all(text_id(order.get(k)) for k in ("stop_request_id","command_id"))):
            raise ValueError("INVALID_HALT")
        self.locked = True
        self.confirmed = None
        self.cancelled = list(self.queue)
        self.queue.clear()
        self.order = deepcopy(order)
        self.generation = order["control_generation"]
        self.window, self.rows, self.previous = [], [], None
        self.messages.clear()
        self.emit("HALT_ACK",stop_request_id=order["stop_request_id"])
        self.brake = self.stop_drive(self.order)
        if self.brake is not None and self.brake["stop_id"] != order["stop_request_id"]:
            raise RuntimeError("WRONG_BRAKE_ID")

    def observe(self, row):
        o = self.order
        if not self.locked or not o or self.confirmed:
            raise ValueError("NO_STOP_PENDING")
        self.rows.append(row)
        t = row["wall_s"]
        if t-self.last_heartbeat >= .15:
            self.emit("HEARTBEAT")
            self.last_heartbeat = t
        prev, self.previous = self.previous, row
        ok = (not self.queue and self.active is None and self.last == o["last_command_id"]
              and row["targets_match"] is True and row["step_fetched"] is True
              and o["accepted_at"] <= row["begin_s"] <= t <= self.clock()
              and t-row["begin_s"] <= .020000001)
        row.update(queue_depth=len(self.queue),active=self.active,barrier=self.locked,
                   last_command_id=self.last,usable=ok)
        if not ok or not prev or not prev["usable"] or t-prev["wall_s"]>.020000001:
            self.window = []
            return
        values = measured(prev,row,self.names)
        if any(abs(v) > (.01 if self.caps["channels"][k]=="rad/s" else .005)
               for k,v in values.items()):
            self.window = []
            return
        self.window.append(dict(wall_s=t,velocities=values))
        if (len(self.rows) < self.minimum_rest_steps or len(self.window) < 6
                or t-self.window[0]["wall_s"] < .1):
            return
        payload = dict(samples=self.window, stop_request_id=o["stop_request_id"],
                       clock_domain=self.caps["clock_domain"], last_command_id=self.last,
                       barrier_installed=self.locked, queue_empty=not self.queue,
                       segment_active=self.active is not None)
        if rest_error(dict(payload,command_id=o["command_id"]),o,self.caps,self.clock()) is None:
            self.emit("REST_SAMPLES", **payload)
            self.confirmed = o["stop_request_id"]

    def poll(self, timeout_ms=0):
        return [self.messages.popleft() for _ in range(min(len(self.messages),256))]
