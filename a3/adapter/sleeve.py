"""Fixed, local Isaac left sleeve profile. Never resolve targets supplied by the UI."""
from copy import deepcopy
from time import perf_counter
import json
from uuid import uuid4

from a3.core.detectors import Detector, identity
from a3.core.guards import (Profile, SCHEMA, observation_error, proposal_error, scene_error, text_id)
from .ipc import DOMAIN, bounds, proof_time, require
from .rest import channel_map

VERSION = "isaac-sleeve/1"
CAPABILITIES_SHA256 = "d4ea0856b98ec49e5c89dbd09f05a7d2bcdc9700e19e022943880783c131e548"
TIME_MARGIN_S = .002  # maximum QPC uncertainty admitted by ipc.bounds
JOINTS = ("shoulder_pan_joint shoulder_lift_joint elbow_joint wrist_1_joint wrist_2_joint wrist_3_joint "
          "WRJ2 WRJ1 FFJ4 LFJ5 MFJ4 RFJ4 THJ5 FFJ3 LFJ4 MFJ3 RFJ3 THJ4 FFJ2 LFJ3 MFJ2 RFJ2 THJ3 "
          "FFJ1 LFJ2 MFJ1 RFJ1 THJ2 LFJ1 THJ1").split()
PROFILE = Profile(attempts=1, allow_geometry=True)
ASSETS = {
    "Assets/Garment/Tops/Collar_Lsleeve_FrontClose/TCLC_018/TCLC_018_obj.usd":
        "c2bd61a9f06f8766125caaf04cabac081b6c795fffed1b37073d2d172db931df",
    "Env_Config/Robot/BimanualDex_Ur10e.py": "dbfc20cb34fa2a9113aae239a93c99a082a0b4131e55e7e27ef2ee5adb407524",
    "Env_Config/Robot/DexLeft_Ur10e.py": "5dbb3132c11bb89bcfcdabbdb0325d15171398f8a5822bfa7196426fc25b379b",
    "Env_StandAlone/BaseEnv.py": "04fc374d5a179d85f8c5e5559927f514d8fd503d484218e3ac460e2a9112e9d2",
}
# A negative alert is not a hold proof. Recovery requires new physical observations.
def displacement(phase, values):
    return values[0]


def sleeve_detector():
    return Detector("left-aperture/1", identity([VERSION, .20, "rad", "below"]),
                    "TCLC_018/left-at-pick", "open-hand-max-delta-rad/1", 1,
                    (("LEFT_HOLD", .20),), 1, .101, displacement, direction="below")


def capabilities(session):
    return dict(source="simulation", schema_version=SCHEMA, profile_version=PROFILE.version,
                device_session=session, clock_domain=DOMAIN, adapter_version=VERSION,
                mode="isolated_simulation", channels=channel_map([JOINTS, JOINTS]),
                operations=["OBSERVE", "NORMAL", "RECOVERY", "HALT"], stages=["LEFT"],
                adjustments=[], phase_rules={"LEFT": {"LEFT_HOLD": True, "OTHER": False, "RELEASE": False}},
                can_measure_rest=True, queue_visible=True, generation_barrier=True,
                clock_comparable=True, assets=ASSETS.copy(), detector=sleeve_detector().metadata())


def write(pipe, row):
    data = json.dumps(row, allow_nan=False, separators=(",", ":")).encode("ascii")
    require(len(data) < 262144, "MESSAGE_SIZE")
    pipe.send_bytes(data)


def read(pipe, timeout=3):
    if not pipe.poll(timeout):
        raise TimeoutError("IPC_TIMEOUT")
    value = json.loads(pipe.recv_bytes(262144))
    require(isinstance(value, dict), "IPC_PROTOCOL")
    return value


class Link:
    """Engine side of a private authenticated, byte-only Windows pipe."""
    expected_caps = staticmethod(capabilities)

    def __init__(self, pipe):
        self.trace = []
        self.caps = None
        self.connect(pipe)

    def connect(self, pipe):
        caps = read(pipe)["caps"]
        require(text_id(caps.get("device_session")) and caps == self.expected_caps(caps["device_session"])
                and (not self.caps or caps == self.caps), "WRONG_DEVICE")
        probes = []
        for _ in range(12):
            start = perf_counter()
            write(pipe, {"ping": True})
            probes.append([start, read(pipe)["stamp"], perf_counter()])
        self.sync = bounds(probes)
        self.trace.append(dict(sync=self.sync))
        self.pipe, self.caps = pipe, caps
        self.halt = None

    def capabilities(self):
        return deepcopy(self.caps)

    def send(self, order):
        if order["operation"] == "HALT":
            self.halt = order
        write(self.pipe, order)
        self.trace.append(dict(sent=perf_counter(), order=order))

    def poll(self, timeout_ms=0):
        rows = []
        while len(rows) < 32 and self.pipe.poll(0):
            msg = read(self.pipe)
            now = perf_counter()
            self.trace.append(dict(received=now, message=msg))
            if msg.get("event") == "REST_SAMPLES":
                if not self.halt or not proof_time(msg["samples"], self.halt, now, self.sync["error_s"]):
                    continue
            rows.append(msg)
        return rows


class Permit:
    """One task per prepared scene. A stop revokes both the offer and the active path."""
    def __init__(self, port):
        self.port = port
        self.task = self.offer = None
        self.trial = uuid4().hex
        self.used, self.grants = set(), set()
        self.sequence = 0
        self.recovered = False

    def accept(self, order):
        p = self.port
        op = order.get("operation")
        require(all(order.get(k) == p.caps[k] for k in
                    ("source","device_session","schema_version","profile_version")), "IDENTITY")
        require(type(order.get("control_generation")) is int, "GENERATION")
        command = order.get("command_id")
        require(text_id(command) and command not in self.used, "DUPLICATE")
        require(type(order.get("sequence_no")) is int and order["sequence_no"] > self.sequence, "SEQUENCE")
        if op == "HALT":
            require(order["control_generation"] > p.generation, "OLD_HALT")
            self.offer = None
        else:
            require(order["control_generation"] == p.generation and
                    (not p.locked or p.confirmed) and not p.active and not p.queue, "BARRIER")
            task = order.get("task_id")
            if self.task is None and text_id(task) and op == "OBSERVE":
                self.task = task
            require(task == self.task and (text_id(task) or
                    (op == "OBSERVE" and order.get("purpose") == "START")), "TASK")
        self.sequence = order["sequence_no"]
        self.used.add(command)

    def first_deadline(self, order, camera_stamp):
        # Snapshot the bound proof before authorize consumes it. Later segments
        # without a proof must not inherit an old window from the previous stop.
        deadline = min(order["valid_until_wall_s"], camera_stamp + 1)
        if self.port.locked:
            require(self.port.confirmed and self.port.window, "REST_EXPIRED")
            deadline = min(deadline, self.port.window[-1]["wall_s"] + 1)
        return deadline - TIME_MARGIN_S

    def authorize(self, order, now):
        p = self.port
        obs, self.offer = self.offer, None
        op = order["operation"]
        allowed = {"schema_version", "source", "device_session", "task_id", "control_generation",
                   "sequence_no", "command_id", "operation", "profile_version", "stage", "phase",
                   "observation_id", "capture_wall_monotonic_s", "valid_until_wall_s", "clock_domain",
                   "proposal_ref", "duration_sim_s", "max_wall_s", "decision_id", "authorization_id",
                   "proof_id"}
        if op == "RECOVERY":
            allowed.update(("policy", "attempt", "recovery_request_id", "conditional_full_task_success"))
        require(order.keys() <= allowed, "UNKNOWN_FIELD")
        require(obs is not None and op in ("NORMAL", "RECOVERY") and self.task and
                order["task_id"] == self.task, "NO_OFFER")
        proposal = obs["proposal"]
        require(obs.get("input_error") is None and not observation_error(obs, p.caps, now)
                and not scene_error(obs, PROFILE)
                and not proposal_error(proposal, op, obs, p.caps, PROFILE), "BAD_OBSERVATION")
        require(all(order.get(k) == obs[k] for k in
                    ("stage", "phase", "observation_id", "capture_wall_monotonic_s", "clock_domain"))
                and all(order.get(k) == proposal[k] for k in
                        ("proposal_ref", "duration_sim_s", "max_wall_s")), "SUBSTITUTED_OFFER")
        require(order.get("valid_until_wall_s") == obs["capture_wall_monotonic_s"]+1
                and now <= order["valid_until_wall_s"]-TIME_MARGIN_S, "EXPIRED")
        grant = order.get("authorization_id")
        require(text_id(order.get("decision_id")) and text_id(grant) and grant not in self.grants, "GRANT")
        require("proof_id" in order and order["proof_id"] == p.confirmed, "PROOF")
        if p.locked:
            require(p.confirmed and p.window and 0 <= now-p.window[-1]["wall_s"] <= 1-TIME_MARGIN_S,
                    "REST_EXPIRED")
        if op == "RECOVERY":
            require(p.locked and not self.recovered and order.get("policy") == "fixed_diagnostic"
                    and type(order.get("attempt")) is int and order["attempt"] == 1
                    and text_id(order.get("recovery_request_id"))
                    and obs["embedding"][0] < .20, "RECOVERY_BLOCKED")
            self.recovered = True
        else:
            require(obs["deviation_clear"] is True, "UNCLEAR")
        self.grants.add(grant)
        p.confirmed, p.locked = None, False
