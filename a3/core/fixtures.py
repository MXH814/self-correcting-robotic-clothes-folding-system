"""Controllable software double for local work. No SDK, image, or device IO."""
from copy import deepcopy
from uuid import uuid4

from .guards import SCHEMA, fresh, supports_cancellation_proof


class FakeClock:
    def __init__(self):
        self.now = 100.

    def __call__(self):
        return self.now

    def advance(self, seconds=.05):
        if seconds < 0:
            raise ValueError("monotonic time cannot go backwards")
        self.now = round(self.now + seconds, 9)


class FakeAdapter:
    """Generate independent input, receipt, measurement and completion events.

    The scenario and fault switches never travel in the observation payload.
    'executed' is a counterfactual software sink, not evidence of motion.
    """
    def __init__(self, clock, scenario="A"):
        self.clock, self.scenario = clock, scenario
        self.device = uid = uuid4().hex
        self.caps = dict(schema_version=SCHEMA, source="synthetic", device_session=uid,
                         profile_version="shirt-1", adapter_version="software-double/1",
                         clock_domain="fixture", clock_comparable=True, can_measure_rest=True,
                         queue_visible=True, generation_barrier=True, can_attest_undispatched=True,
                         channels={"joint": "rad/s", "gripper": "m/s"},
                         operations=["HALT", "OBSERVE", "NORMAL", "RECOVERY", "ADJUST"],
                         phase_rules={"LEFT": {"LEFT_SLEEVE_HOLD": True},
                                      "RIGHT": {"RIGHT_SLEEVE_HOLD": True},
                                      "FINISH": {"RELEASE": False}},
                         stages=["LEFT", "RIGHT", "FINISH"], adjustments=["realign"])
        self.sent, self.executed, self.rejected = [], [], []
        self._seen, self._feedback = set(), []
        self._identity = self._last_motion = None
        self._proof = self._read = self._completion = None
        self._generation = self._seq = self.frames = 0
        self._step = self.adjustments = 0
        self._sim = 0.
        self._recovered = False
        self.auto_rest = self.auto_observation = self.auto_finish = self.connected = True
        self.mutate_observation = self.mutate_proof = None
        self.rejected_return = scenario == "D"
        self.age_s, self.force_alert = 0., False

    def capabilities(self):
        return deepcopy(self.caps)

    def make_feedback(self, order, event, **extra):
        self._seq += 1
        return dict(event=event, source="synthetic", schema_version=SCHEMA, device_session=self.device,
                    task_id=order["task_id"], control_generation=order["control_generation"],
                    command_id=order["command_id"], device_sim_s=self._sim,
                    sequence_no=self._seq, **extra)

    def send(self, order):
        self.sent.append(deepcopy(order))
        if not self.connected:
            raise ConnectionError("fixture offline")
        cmd, op = order["command_id"], order["operation"]
        if order["source"] != "synthetic" or order["device_session"] != self.device:
            raise ValueError("synthetic messages only")
        if cmd in self._seen:
            self.rejected.append("DUPLICATE")
            return
        self._seen.add(cmd)
        if order["control_generation"] < self._generation:
            self.rejected.append("OLD_GENERATION")
            return
        self._identity = order
        self._generation = order["control_generation"]
        if op == "HALT":
            self._read = self._completion = None
            self._feedback.append(self.make_feedback(order, "HALT_ACK",
                                                     stop_request_id=order["stop_request_id"],
                                                     **self._barrier_evidence(order)))
            self._proof = (order, self.clock())
        elif op == "OBSERVE":
            if order["purpose"] == "START":
                self._step = self.adjustments = 0
                self._recovered = False
            self._read = order
        elif op in ("NORMAL", "ADJUST", "RECOVERY"):
            if (not order.get("authorization_id") or self._completion or self._proof
                    or not fresh(order["capture_wall_monotonic_s"], self.clock())
                    or self.clock() > order["valid_until_wall_s"]):
                self.rejected.append("INVALID_ORDER")
                self._feedback.append(self.make_feedback(order, "REJECTED"))
                return
            self._last_motion = cmd
            self.executed.append(deepcopy(order))
            self._completion = order
        else:
            raise ValueError(op)

    def _barrier_evidence(self, order):
        # The sink knows every command it has received, independently of
        # the coordinator's send log. Recheck this at ACK and measurement.
        command = order.get("last_command_id")
        if (supports_cancellation_proof(self.caps)
                and command and command not in self._seen
                and "previous_command_id" in order and order["previous_command_id"] == self._last_motion):
            return {"undispatched_command_id": command}
        return {}

    def proof(self, order, sent):
        samples = [dict(wall_s=sent + i * .02, velocities={"joint": .002, "gripper": .001})
                   for i in range(6)]
        msg = self.make_feedback(order, "REST_SAMPLES", samples=samples,
                                 stop_request_id=order["stop_request_id"],
                                 last_command_id=self._last_motion, clock_domain="fixture",
                                 barrier_installed=True, queue_empty=True, segment_active=False,
                                 **self._barrier_evidence(order))
        if self.mutate_proof:
            self.mutate_proof(msg)
        return msg

    def observation(self, order):
        self.frames += 1
        self._sim = round(self._sim + .1, 8)
        purpose = order["purpose"]
        frame = str(self.frames)
        phase = ["LEFT_SLEEVE_HOLD", "RIGHT_SLEEVE_HOLD", "RELEASE", "RELEASE"][self._step]
        stage = self.caps["stages"][min(2, self._step)]
        anomaly = self.force_alert or (self.scenario == "B" and not self._recovered and self._step == 0)
        op = {"ADJUST": "ADJUST", "PREFLIGHT": "RECOVERY"}.get(purpose, "NORMAL")
        proposal = dict(proposal_ref="fixture:" + frame, profile_version="shirt-1",
                        observation_id="obs-" + frame, operation=op, adjustment_id=order["adjustment_id"],
                        duration_sim_s=.2, max_wall_s=.8, path_checked=True, bounds_checked=True,
                        speed_checked=True, preconditions_met=True)
        obs = dict(observation_id="obs-" + frame, frame_id=frame, sim_time_s=self._sim,
                   read_sim_time_s=self._sim, stage=stage, phase=phase, expected_hold=self._step < 2,
                   clock_domain="fixture", capture_wall_monotonic_s=self.clock() - self.age_s,
                   camera_ref="fixture:camera:" + frame, joint_ref="fixture:joints:" + frame,
                   encoder_reference="scalar/1", context_reference="fixture",
                   embedding=[.99 if anomaly else .01], profile_version="shirt-1",
                   garment="TCLC_018", goal="fold-tops/1", confidence=.99,
                   calibrated=True, ready=True, inside_workspace=True, pose_valid=True,
                   joints_finite=True, queue_empty=True, segment_active=False,
                   deviation_clear=not anomaly or purpose == "START", goal_visible=self._step == 3, grippers_released=self._step == 3,
                   iou=.91, centroid_error_w0=.02, proposal=proposal)
        if purpose == "RETURN" and self.rejected_return:
            self.rejected_return = False
            obs["inside_workspace"] = False
        if self._recovered and self._step == 0:
            obs["hold"] = dict(observation_id=obs["observation_id"], status="HELD",
                               source="camera_gripper", evidence_ref="fixture:" + frame)
        if self.scenario == "C" and purpose == "MONITOR":
            obs.pop("embedding")
            obs["input_error"] = "MODEL_OR_CALIBRATION_UNAVAILABLE"
            self.auto_rest = False
        if self.mutate_observation:
            self.mutate_observation(obs, purpose)
        return self.make_feedback(order, "OBSERVATION", observation=obs)

    def poll(self, timeout_ms):
        if not self.connected or self._identity is None:
            return []
        result, self._feedback = self._feedback, []
        if self._proof and self.auto_rest:
            order, sent = self._proof
            if self.clock() >= sent + .1:
                result.append(self.proof(order, sent))
                self._proof = None
        if self._read and self.auto_observation:
            result.append(self.observation(self._read))
            self._read = None
        if self._completion and self.auto_finish:
            order, self._completion = self._completion, None
            if order["operation"] == "NORMAL":
                self._step += 1
            elif order["operation"] == "RECOVERY":
                self._recovered = True
            elif order["operation"] == "ADJUST":
                self.adjustments += 1
            self._sim = round(self._sim + order["duration_sim_s"], 8)
            result.append(self.make_feedback(order, "SEGMENT_FINISHED", queue_empty=True,
                                             segment_active=False, stage_complete=True,
                                             stage=order["stage"], evidence_ref="fixture:done"))
        result.append(self.make_feedback(self._identity, "HEARTBEAT"))
        return result


def intent(view, action, **payload):
    request = uuid4().hex
    start = action in ("START", "CANCEL_START")
    return dict(schema_version=SCHEMA, source="synthetic",
                request_id=request, idempotency_key="fixture-request." + request, action=action,
                task_id=None if start else view["task_id"],
                control_generation=None if start else view["control_generation"], payload=payload)


HOUSEHOLD = dict(user_id="fixture-user", session_id="fixture-session", role="HOUSEHOLD")
REVIEWER = dict(user_id="fixture-reviewer", session_id="review-session", role="MAINTAINER")
