"""Single writer for task, device, and authority state.

The adapter has a bounded, nonblocking send/poll contract. HALT bypasses
scoring, acquisition, and the regular order pipeline. No SDK imports here.
"""
from dataclasses import asdict
from uuid import uuid4

from .assembly import STANDARD, capability_id, validate_simulation
from .detectors import Finding, Monitor, number
from .guards import (ACTIVE, SCHEMA, TERMINAL, capabilities_error, fresh, goal_matches,
                     observation_error, proposal_error, rest_error, scene_error,
                     supports_cancellation_proof, text_id)
from .state import Budget, Task
from .worker import score


# Keep the reported input category in the journal. Only stable business
# codes reach the household view, never arbitrary adapter messages.
INPUT_REASONS = {
    "OUTSIDE_CUFF": "ORIGINAL_CUFF_UNCONFIRMED",
    "MISSING_MATERIAL_POINTS": "MATERIAL_TRACKING_UNAVAILABLE",
    "MISSING_SENSOR": "GRASP_SENSOR_UNAVAILABLE",
    "MODEL_OR_CALIBRATION_UNAVAILABLE": "MODEL_OR_CALIBRATION_UNAVAILABLE",
}


def uid():
    return uuid4().hex


class Runtime:
    def __init__(self, adapter, caps, profile, detector, clock, executor, ledger,
                 source, generation, *, policy=None):
        # The stop-only laboratory also constructs a Runtime; it has no motion policy.
        if policy is None and source == "simulation" and caps.get("mode") == "isolated_simulation":
            policy = validate_simulation(detector, caps, capability_id(caps), profile)
        self.policy = policy or STANDARD
        self.adapter, self.caps = adapter, caps
        self.profile, self.source = profile, source
        self.settings_revision = 0
        self.detector, self.monitor = detector, Monitor(detector)
        self.clock, self.executor, self.ledger = clock, executor, ledger
        self.generation, self.order_seq = generation, 0
        self.release = None
        self.t = Task()
        self.budget = Budget(profile)
        self.stop, self.proof_at, self.halt = "UNCONFIRMED", None, None
        self.last_command = self.inflight = self.accepted = None
        self._unsettled = self._undispatched_ack = None
        self._initial_proof = self._normal_renewal = None
        self.measure_at_entry = False
        self.validation = self.preflight = self.verifying = None
        self.acquisition = self.pending = self.adjustment = None
        self.finishing = self.lost = self.broken = False
        self.last_contact = self.last_ui = clock()
        self.last_heartbeat = None
        self._device_scope = None
        self.last_feedback = -1
        self.seen_frames = set()
        self.last_capture = None
        self.last_render = None
        self.request = self.proof = None
        self.committed = self.committed_terminal = False
        self.seen_observations = set()
        self.orphans = []
        self._halt("BOOT")

    def allowed(self):
        t = self.t
        if self.broken or self.lost:
            return []
        if self.validation == "START":
            return ["CANCEL_START"]
        if not t.live:
            if t.task_id and self.policy.single_trial:
                return []  # a new trial requires a newly prepared scene and session
            return ["START"] if self.stop == "CONFIRMED" else []
        actions = ["TERMINATE"]
        if self.validation or self.finishing:
            return actions
        if t.state in ACTIVE:
            actions.append("PAUSE")
        if self.stop == "CONFIRMED":
            if t.state == "PAUSED":
                actions += ["RESUME", "ASK_HELP"]
            if t.state == "WAITING_ASSISTANCE" and "ADJUST" in self.caps["operations"]:
                actions.append("TAKE_CONTROL")
        if t.state == "ASSISTING" and t.authority == "MANUAL":
            if self.inflight is None and self.accepted is None and not self.adjustment:
                actions.extend(("ADJUST", "RETURN"))
        return actions

    def view(self):
        t = self.t
        return dict(schema_version=SCHEMA, source=self.source, task_id=t.task_id,
                    control_generation=self.generation, sequence_no=t.seq, state=t.state,
                    request_id=t.request_id, reason_code=t.reason, stop=self.stop,
                    authority=t.authority, allowed=self.allowed(), stage=t.stage,
                    attempts=t.attempts, remaining=self.budget.remaining(t, self.clock()),
                    last_confirmed_at=self.proof_at, profile_version=self.profile.version,
                    result=t.result(), integrity=t.integrity, evaluation_eligible=False,
                    task_scope=self.policy.scope, help_reason=t.help_reason,
                    help_observation_id=t.help_observation_id,
                    evidence_mode="geometry_diagnostic" if self.profile.allow_geometry
                    else "observable_only", validation_origin=self.validation,
                    pending_stop=self.halt is not None, method=self.detector.method,
                    unusable=self.t.unusable, billable=False, elapsed_active_sim_s=t.used_sim_s,
                    estimated_usd=self.budget.cost(self.clock()), recovery_mode=(
                        "fixed_diagnostic" if self.profile.recovery else "disabled"))

    def log(self, event, *, receipt=None, **fields):
        self.t.seq += 1
        if not self.broken:
            self.ledger.append(self.t.owner, self.view(), event, self.clock(), fields, receipt)
            self.committed = self.t.task_id is not None
            self.committed_terminal = self.t.state in TERMINAL

    def _transition(self, state, reason=None, authority="NONE"):
        self.t.state, self.t.reason, self.t.authority = state, reason, authority
        if state in TERMINAL:
            if self.t.recovery == "CHECK_PENDING":
                self.t.recovery = "UNCONFIRMED"
            self.t.terminal_reason = reason

    def _order(self, operation, **extra):
        self.order_seq += 1
        return dict(schema_version=SCHEMA, source=self.source, task_id=self.t.task_id,
                    device_session=self.caps["device_session"], control_generation=self.generation,
                    sequence_no=self.order_seq, command_id=uid(), operation=operation,
                    profile_version=self.profile.version, **extra)

    def _invalidate(self, *, revoke=True):
        if revoke:
            self.generation += 1
            self.proof = None
        self.t.unusable = 0
        self.monitor.reset()
        self.t.clear.clear()
        self.t.goal.clear()
        if self.pending:
            self._discard_worker(self.pending)
            self.budget.release(self.pending["id"])
        self.pending = self.acquisition = self.adjustment = self.accepted = None
        self.inflight = None
        self.t.authority = "NONE"

    def _discard_worker(self, job):
        # The service can stop the isolated child off-lock. The reference
        # thread cannot kill a running library call. Neither can change state.
        if not job["future"].cancel():
            interrupt = getattr(self.executor, "interrupt", None)
            if interrupt:
                interrupt(job["future"])
            self.orphans.append((job["future"], job["id"], job["generation"], self.t.task_id))

    def _audit_late(self):
        for item in self.orphans[:]:
            future, decision, generation, task = item
            if future.done():
                self.orphans.remove(item)
                if task == self.t.task_id:
                    self.log("LATE_SCORE_DISCARDED", decision_id=decision,
                             original_generation=generation)

    def _transmit(self, order):
        self.adapter.send(dict(order))
        # A local revocation or rejected START need not reach the device. Keep
        # its actual feedback stream and sequence until a new generation is sent.
        scope = (order["task_id"], order["control_generation"])
        if self._device_scope is None or scope[1] != self._device_scope[1]:
            self.last_feedback = -1
        self._device_scope = scope

    def preempt_motion(self, intent):
        """Fence the last send without committing a terminal user outcome."""
        reason = {"TERMINATE": "TERMINATED", "PAUSE": "USER_PAUSE"}[intent["action"]]
        self._halt(reason, trigger_request_id=intent["request_id"])

    def _halt(self, reason, *, uncertain=False, trigger_request_id=None):
        self._normal_renewal = None
        previous = self.pending and self.pending["id"]
        revoked = self.accepted and self.accepted["command_id"]
        self._invalidate()
        self.stop = "UNCONFIRMED" if uncertain else "REQUEST_ACCEPTED"
        order = self._order("HALT", stop_request_id=uid(), last_command_id=self.last_command)
        self._undispatched_ack = None
        # A one-slot transport can revoke the most recent send before it
        # reaches the sink. Keep the preceding ID across timeouts and rechecks.
        if self._unsettled and supports_cancellation_proof(self.caps):
            order["previous_command_id"] = self._unsettled["previous_command_id"]
        order["accepted_at"] = self.clock()
        self.halt = order if not uncertain else None
        try:
            self._transmit(order)
        except Exception:
            self.stop, self.halt, self.lost = "UNCONFIRMED", None, True
            if self.t.live:
                self._transition("FAILED", "ADAPTER_DISCONNECTED")
            if self.validation == "START":
                self._transition("READY", "ADAPTER_DISCONNECTED")
            self.validation, self.finishing = None, False
        self.log("HALT_REQUESTED", reason=reason, order=order,
                 trigger_request_id=trigger_request_id or self.t.request_id,
                 cancelled_decision=previous, revoked_command=revoked,
                 last_heartbeat_at=self.last_heartbeat, help_observation_id=self.t.help_observation_id)
        if self.lost:
            self._reject_pending("ADAPTER_DISCONNECTED")

    def _renew_normal_proof(self):
        # A valid proof can expire during the first clear window, after a
        # journal write or in a transport mailbox. Revoke the order and take
        # a new window, at most once. A newer stop cancels this renewal.
        if self._normal_renewal:
            self._help("REST_EXPIRED")
            return
        self.t.reason = "REST_PENDING"
        self._halt("RENEW_NORMAL_PROOF")
        if self.halt:
            self._normal_renewal = self.halt["stop_request_id"]

    def _reject_pending(self, reason):
        if self.request and self.request["action"] in ("START", "RESUME", "RETURN", "TAKE_CONTROL", "ADJUST"):
            self._finish_request("VALIDATION_REJECTED", "REJECTED", reason)

    def fatal(self, reason, *, disconnected=False):
        if self.t.live:
            self._transition("FAILED", reason)
        elif self.validation == "START":
            self._transition("READY", reason)
        self.validation = self.preflight = self.verifying = None
        self.finishing = False
        self.lost = disconnected
        self._halt(reason, uncertain=disconnected)
        self._reject_pending(reason)

    def storage_failed(self):
        if not self.broken:
            self.broken = True
            self.t.integrity = "WRITE_FAILED"
            if not self.committed:
                self.t.task_id = None
                self._transition("READY", "LOG_WRITE_FAILED")
            elif not self.committed_terminal:
                self._transition("FAILED", "LOG_WRITE_FAILED")
            self.fatal("LOG_WRITE_FAILED", disconnected=True)

    def recover_device(self):
        caps = self.adapter.capabilities()
        if (self.broken or self.t.live or self.halt or self.validation
                or capabilities_error(caps, self.profile, self.source)
                or caps != self.caps):
            raise ValueError("RECOVERY_NOT_PERMITTED")
        self.lost, self.last_contact = False, self.clock()
        self.last_heartbeat = None
        self._halt("EXPLICIT_DEVICE_RECHECK")

    def _help(self, reason, observation_id=None):
        self.t.asked_help = True
        self.t.help_reason = reason
        self.t.help_observation_id = observation_id
        if self.verifying and self.t.recovery == "CHECK_PENDING":
            self.t.recovery = "UNCONFIRMED"
        self.preflight = self.verifying = self.validation = None
        self.finishing = False
        self._transition("WAITING_ASSISTANCE", reason)
        self._halt(reason)

    def _finish_request(self, event, disposition, reason=None):
        intent = self.request
        self.request = None
        receipt = dict(request_id=intent["request_id"], disposition=disposition,
                       reason_code=reason, task_id=self.t.task_id)
        self.log(event, receipt=(intent["idempotency_key"], receipt), action=intent["action"])

    def _validation_failure(self, reason):
        target = {"START": "READY", "RESUME": "PAUSED", "RETURN": "WAITING_ASSISTANCE"}
        origin, self.validation = self.validation, None
        self._transition(target[origin], reason)
        self.acquisition = None
        self._finish_request("VALIDATION_REJECTED", "REJECTED", reason)
        if origin == "START":
            self.t.session = ""

    def _begin(self, intent, user, session):
        self.t = Task(owner=user, session=session, request_id=intent["request_id"])
        self.budget = Budget(self.profile)
        self.last_ui = self.clock()
        self.committed = self.committed_terminal = False
        self.seen_frames.clear()
        self.seen_observations.clear()
        self.last_capture = self.last_render = None
        self._transition("VALIDATING")
        self.validation = "START"
        self.log("VALIDATION_STARTED", origin="START")
        if (intent["payload"]["prepared"] is not True
                or intent["payload"]["profile_version"] != self.profile.version):
            self._validation_failure("PREPARATION_REQUIRED")
        elif self.measure_at_entry or not fresh(self.proof_at, self.clock()):
            self._halt("RENEW_START_PROOF")

    def accept_intent(self, intent, user, session, *, halted=False):
        t, action = self.t, intent["action"]
        if self.validation and self.request:
            self._finish_request("VALIDATION_CANCELLED", "REJECTED", "CANCELLED")
        self.request = intent
        if action in ("START", "RESUME", "RETURN"):
            self._initial_proof = self.proof
        if action == "START":
            self._begin(intent, user, session)
            return
        t.request_id = intent["request_id"]
        if action == "CANCEL_START":
            self.validation, self.acquisition = None, None
            self._transition("READY", "CANCELLED")
            t.session = ""
        elif action == "TERMINATE":
            self.finishing = False
            self.validation = self.preflight = self.verifying = None
            self._transition("TERMINATED", "USER_TERMINATED")
            if not halted:
                self._halt("TERMINATED")
        elif action == "PAUSE":
            self._pause("USER_PAUSE", halted=halted)
        elif action == "ASK_HELP":
            self._help("USER_HELP")
        elif action in ("RESUME", "RETURN"):
            self.validation = action
            self._transition("VALIDATING", "REST_PENDING")
            if action == "RETURN" or self.measure_at_entry or not fresh(self.proof_at, self.clock()):
                self._halt(action)
            self.log("VALIDATION_STARTED", origin=action)
            return
        elif action == "TAKE_CONTROL":
            if not fresh(self.proof_at, self.clock()):
                self.validation = action
                self._halt("RENEW_MANUAL_PROOF")
                return
            self._grant_manual()
        elif action == "ADJUST":
            if self.stop == "CONFIRMED" and (self.measure_at_entry or not fresh(self.proof_at, self.clock())):
                self.validation = "ADJUST"
                self._halt("RENEW_MANUAL_PROOF")
                return
            self.adjustment = intent["payload"]["adjustment_id"]
        self._finish_request("INTENT_ACCEPTED", "ACCEPTED")

    def _grant_manual(self):
        self.validation = None
        self._invalidate(revoke=False)
        self.t.assisted = True
        self.t.help_reason = self.t.help_observation_id = None
        self._transition("ASSISTING", authority="MANUAL")

    def _pause(self, reason, *, halted=False):
        self.t.saved_state = self.t.state
        self.finishing = False
        self.preflight = self.verifying = None
        self._transition("PAUSED", reason)
        if not halted:
            self._halt(reason)

    def ui_lost(self):
        self.t.session = ""
        if self.validation:
            if self.validation in ("TAKE_CONTROL", "ADJUST"):
                self.validation = None
                self._transition("WAITING_ASSISTANCE", "UI_DISCONNECTED")
                self._finish_request("TAKEOVER_CANCELLED", "REJECTED", "UI_DISCONNECTED")
            else:
                self._validation_failure("UI_DISCONNECTED")
        elif self.t.state in ACTIVE:
            self._pause("UI_DISCONNECTED")
        elif self.t.state == "ASSISTING":
            self._help("UI_DISCONNECTED")
        self.log("UI_SESSION_LOST")

    def watchdog(self):
        now = self.clock()
        if self.broken or self.lost:
            return
        if now - self.last_contact > 1:
            self.fatal("ADAPTER_DISCONNECTED", disconnected=True)
            return
        if self.halt and now - self.halt["accepted_at"] > 1:
            self.stop, self.halt, self.finishing = "UNCONFIRMED", None, False
            if self.t.live:
                self._transition("FAILED", "REST_TIMEOUT")
            elif self.validation == "START":
                self._transition("READY", "REST_TIMEOUT")
            self.validation = None
            self._invalidate()
            self.log("REST_TIMEOUT")
            self._reject_pending("REST_TIMEOUT")
            return
        if self.inflight and now > self.command_deadline:
            self.fatal("EXECUTION_UNCERTAIN")
            return
        if self.t.live and self.budget.cost(now) >= self.profile.cap_usd:
            self.fatal("COST_EXHAUSTED")
        if self.t.session and (self.t.live or self.validation) and now - self.last_ui > 5:
            self.ui_lost()

    def _rest(self, msg):
        error = rest_error(msg, self.halt, self.caps, self.clock())
        renewing = self._normal_renewal == self.halt["stop_request_id"]
        if msg.get("undispatched_command_id") != self._undispatched_ack:
            error = "REST_IDENTITY"
        if renewing and self._unsettled and not self._undispatched_ack:
            # REJECTED alone cannot prove that the motion never reached the sink.
            error = "REST_IDENTITY"
        if error:
            self.log("REST_REJECTED", reason=error)
            return
        if self._undispatched_ack:
            self.last_command = msg["last_command_id"]
            if self._unsettled["operation"] == "RECOVERY":
                self.t.recovery = "UNCONFIRMED"
        self._unsettled = self._undispatched_ack = None
        self.proof_at = msg["samples"][-1]["wall_s"]
        self.proof = msg["stop_request_id"]
        self.stop, self.halt = "CONFIRMED", None
        self.budget.outstanding.clear()
        if renewing and self.t.state == "RUNNING":
            self.t.authority, self.t.reason = "AUTO", None
        if self.finishing:
            self.finishing = False
            self._transition("COMPLETED", "DR03_AND_REST")
        if self.t.state in TERMINAL:
            self.budget.finish(self.clock())
        self.log("REST_CONFIRMED", evidence=msg)
        if self.validation in ("TAKE_CONTROL", "ADJUST"):
            self._grant_manual()
            self.adjustment = self.request["payload"].get("adjustment_id")
            self._finish_request("INTENT_ACCEPTED", "ACCEPTED")

    def _validated(self, obs):
        t, origin = self.t, self.validation
        target = t.saved_state if origin == "RESUME" else "RUNNING"
        stage_index = min(len(t.stages), len(self.caps["stages"]) - 1)
        if obs["stage"] != self.caps["stages"][stage_index]:
            self._validation_failure("STAGE_MISMATCH")
            return
        if ((target == "RUNNING" and obs.get("deviation_clear") is not True)
                or (target == "RECOVERING" and type(obs.get("deviation_clear")) is not bool)):
            self._validation_failure("DEVIATION_UNRESOLVED")
            return
        if origin == "START":
            t.task_id = uid()
            t.seq = 0
            self.budget.start = self.clock()
        self.validation = None
        self._invalidate(revoke=False)
        self._transition(target, authority="AUTO")
        t.stage, t.last_sim_s = obs["stage"], obs["sim_time_s"]
        if target == "RECOVERING":
            if not obs["deviation_clear"]:
                self.preflight = dict(id=uid(), phase=obs["phase"],
                                      captured=obs["capture_wall_monotonic_s"])
            elif t.recovery == "CHECK_PENDING":
                self.verifying = dict(phase=obs["phase"], finish_sim_s=obs["sim_time_s"])
                t.authority = "NONE"
        elif t.recovery == "CHECK_PENDING":
            t.recovery = "UNCONFIRMED"
        intent = self.request
        self.request = None
        receipt = dict(request_id=t.request_id, disposition="ACCEPTED", reason_code=None, task_id=t.task_id)
        self.log("VALIDATION_ACCEPTED", receipt=(intent["idempotency_key"], receipt),
                 origin=origin, observation_id=obs["observation_id"], proof_id=self.proof,
                 recovery_request_id=self.preflight["id"] if self.preflight else None,
                 profile=self.profile.snapshot(), settings_revision=self.settings_revision,
                 detector=self.detector.metadata(), release=self.release,
                 capabilities=self.caps)

    def feedback(self, msg):
        if self.broken or self.lost:
            return
        if not isinstance(msg, dict) or any(msg.get(k) != v for k, v in (
                ("schema_version", SCHEMA), ("source", self.source),
                ("device_session", self.caps["device_session"]))):
            self.log("FOREIGN_FEEDBACK")
            return
        if msg.get("event") == "FAULT":
            self.fatal("ADAPTER_DISCONNECTED", disconnected=True)
            return
        scope = (msg.get("task_id"), msg.get("control_generation"))
        current = scope == (self.t.task_id, self.generation)
        # Only reachability can outlive a task identity. Never accept a late
        # stop proof, observation or completion through the idle heartbeat path.
        if msg.get("event") == "HEARTBEAT":
            valid_scope = scope == self._device_scope and (
                current or not (self.t.live or self.validation or self.halt))
        else:
            valid_scope = current
        if type(scope[1]) is not int or not valid_scope:
            self.log("OLD_GENERATION", received_id=msg.get("command_id"))
            return
        seq = msg.get("sequence_no")
        if type(seq) is not int or seq <= self.last_feedback:
            self.log("DUPLICATE_FEEDBACK")
            return
        self.last_feedback = seq
        event, cmd = msg.get("event"), msg.get("command_id")
        if event not in ("HEARTBEAT", "OBSERVATION", "REST_SAMPLES", "HALT_ACK",
                         "SEGMENT_FINISHED", "REJECTED"):
            self.log("INVALID_FEEDBACK")
            return
        if event == "HEARTBEAT":
            self.last_contact = self.last_heartbeat = self.clock()
        if self.t.live or self.stop in ("REQUEST_ACCEPTED", "STOPPING"):
            t = msg.get("device_sim_s")
            if not number(t) or t < 0 or (self.t.last_sim_s is not None and t < self.t.last_sim_s):
                self.fatal("DEVICE_CLOCK_INVALID", disconnected=True)
                return
            if self.t.task_id is not None:
                if self.t.last_sim_s is not None and (self.t.state in ACTIVE or self.halt):
                    self.t.used_sim_s += t - self.t.last_sim_s
                self.t.last_sim_s = t
                if self.t.live and self.t.used_sim_s >= self.profile.max_active_s:
                    self.fatal("TIME_EXHAUSTED")
                    return
        if event == "HEARTBEAT":
            return
        if (event == "HALT_ACK" and self.halt and self.halt["command_id"] == cmd
                and msg.get("stop_request_id") == self.halt["stop_request_id"]):
            if self.stop == "STOPPING":
                self.log("DUPLICATE_FEEDBACK")
                return
            if "undispatched_command_id" in msg and not text_id(msg["undispatched_command_id"]):
                self.log("INVALID_FEEDBACK")
                return
            self.stop = "STOPPING"
            self._undispatched_ack = msg.get("undispatched_command_id")
            self.log("HALT_ACK", command_id=cmd, undispatched_command_id=self._undispatched_ack)
        elif event == "REST_SAMPLES" and self.halt:
            self._rest(msg)
        elif event == "OBSERVATION" and self.acquisition and self.acquisition["command_id"] == cmd:
            self.acquisition = None
            self._observation(msg.get("observation"))
        elif event == "SEGMENT_FINISHED" and self.inflight and self.inflight["command_id"] == cmd:
            self._segment_done(msg)
        elif event == "REJECTED" and any(x and x["command_id"] == cmd for x in
                                         (self.inflight, self.acquisition, self.halt)):
            if self.halt:
                self.fatal("HALT_REJECTED", disconnected=True)
            elif self.validation:
                self._validation_failure("ADAPTER_REJECTED")
            elif (self.inflight and self.policy.fatal_expiry
                  and msg.get("reason_code") == "DISPATCH_EXPIRED"):
                # Do not infer rest or rewind last_command from a rejection.
                self.fatal("DISPATCH_EXPIRED")
            elif (self.inflight and self.inflight["operation"] == "NORMAL" and self.inflight["proof_id"]
                  and msg.get("reason_code") == "REST_EXPIRED" and supports_cancellation_proof(self.caps)):
                self._renew_normal_proof()
            else:
                self._help("ADAPTER_REJECTED")
        else:
            self.log("UNMATCHED_FEEDBACK", received_id=cmd)

    def _segment_done(self, msg):
        if (msg.get("queue_empty") is not True or msg.get("segment_active") is not False
                or not text_id(msg.get("evidence_ref")) or not number(msg.get("device_sim_s"))):
            self.fatal("EXECUTION_UNCERTAIN")
            return
        order, self.inflight = self.inflight, None
        self._unsettled = self._normal_renewal = None
        self.budget.release(order["command_id"])
        op = order["operation"]
        if op == "RECOVERY":
            self.verifying = dict(phase=order["phase"], finish_sim_s=msg["device_sim_s"])
            self.preflight = None
            self.t.recovery = "CHECK_PENDING"
            self.t.reason = "HOLD_CHECK_PENDING"
            self.t.authority = "NONE"
            self.monitor.reset()
        if op == "NORMAL" and msg.get("stage_complete") is True:
            index = len(self.t.stages)
            if (index >= len(self.caps["stages"]) or self.caps["stages"][index] != order["stage"]
                    or msg.get("stage") != order["stage"]):
                self.fatal("STAGE_ORDER")
                return
            self.t.stages.append(order["stage"])
        self.t.clear.clear()
        self.log("SEGMENT_FINISHED", command_id=order["command_id"], operation=op,
                 stage_complete=msg.get("stage_complete") is True, queue_empty=True, segment_active=False,
                 stage=order["stage"], stages=list(self.t.stages), evidence_ref=msg["evidence_ref"],
                 device_sim_s=msg["device_sim_s"])
        if self.policy.diagnostic_only and self.t.stages == self.caps["stages"]:
            self._help("SLEEVE_ONLY")

    def _unusable(self, reason, decision_id):
        self.t.unusable += 1
        self.monitor.reset()
        self.t.clear.clear()
        self.t.goal.clear()
        self.log("UNUSABLE", decision_id=decision_id, reason=reason, count=self.t.unusable)
        if self.t.unusable >= 3:
            self._help("THREE_UNUSABLE")

    def _observation(self, obs):
        if not isinstance(obs, dict):
            obs = {}
        issue = observation_error(obs, self.caps, self.clock())
        if not issue:
            frame, cap = obs["frame_id"], obs["capture_wall_monotonic_s"]
            if ((self.last_capture is not None and cap <= self.last_capture)
                    or (self.last_render is not None and obs["sim_time_s"] <= self.last_render)
                    or frame in self.seen_frames or obs["observation_id"] in self.seen_observations):
                issue = "REPEATED_OBSERVATION"
            else:
                self.seen_frames.add(frame)
                self.seen_observations.add(obs["observation_id"])
                self.last_capture, self.last_render = cap, obs["sim_time_s"]
        issue = issue or scene_error(obs, self.profile)
        error = obs.get("input_error")
        if error is not None and not text_id(error):
            error = "INVALID_INPUT_ERROR"
        reason = INPUT_REASONS.get(error, "GRASP_EVIDENCE_INVALID") if error is not None else None
        if self.validation:
            issue = issue or reason
            if issue:
                self._validation_failure(issue)
            elif not fresh(self.proof_at, self.clock()):
                if self.proof and self.proof == self._initial_proof:
                    self._halt("RENEW_VALIDATION_PROOF")
                else:
                    self._validation_failure("STALE_REST")
            else:
                self._validated(obs)
            return
        decision = uid()
        if issue:
            if issue in ("STALE_OBSERVATION", "REPEATED_OBSERVATION") and self.t.state in ACTIVE:
                self._unusable(issue, decision)
            else:
                self._help(issue)
            return
        self.t.stage = obs["stage"]
        self.log("OBSERVATION", observation_id=obs["observation_id"], frame_id=obs["frame_id"],
                 phase=obs["phase"], stage=self.t.stage, sim_time_s=obs["sim_time_s"],
                 capture_wall_monotonic_s=self.last_capture, decision_id=decision,
                 input_error=error, input_reason=reason,
                 confidence=obs["confidence"], expected_hold=obs["expected_hold"],
                 read_sim_time_s=obs["read_sim_time_s"], clear=obs.get("deviation_clear") is True,
                 visible_goal=obs.get("goal_visible") is True,
                 released=obs.get("grippers_released") is True,
                 iou=obs.get("iou") if number(obs.get("iou")) else None,
                 centroid_error_w0=obs.get("centroid_error_w0")
                 if number(obs.get("centroid_error_w0")) else None)
        if reason and (self.t.state in ACTIVE or self.adjustment):
            self._help(reason, obs["observation_id"])
            return
        if self.adjustment:
            self._authorize("ADJUST", obs, decision)
            return
        if self.t.state not in ACTIVE:
            return
        if (self.t.state == "RECOVERING" and obs.get("goal_visible") is True
                and not obs["expected_hold"] and obs.get("deviation_clear") is True
                and self.t.stages == self.caps["stages"]):
            self.preflight = self.verifying = None
            self._transition("RUNNING", "OBSERVE_GOAL_ONLY", "AUTO")
            self.log("RECOVERY_TO_GOAL", decision_id=decision)
        if not obs["expected_hold"]:
            if self.preflight or self.verifying or obs["phase"] not in ("OTHER", "RELEASE"):
                self._help("UNEXPECTED_PHASE")
                return
            self.monitor.reset()
            self._decide(obs, Finding("NORMAL", "OUTSIDE_EXPECTED_HOLD"), decision)
            return
        if obs["phase"] not in dict(self.detector.thresholds):
            self._help("UNSUPPORTED_HOLD")
            return
        try:
            features = self.detector.features(obs)
        except ValueError as exc:
            self._help(str(exc))
            return
        if not self.budget.reserve(decision, 2., self.clock()):
            self.fatal("COST_RESERVATION_FAILED")
            return
        self.log("DECISION_STARTED", decision_id=decision, observation_id=obs["observation_id"],
                 reservation_usd=self.budget.outstanding[decision])
        started = self.clock()
        future = self.executor.submit(score, self.detector, obs["phase"], features,
                                      self.last_capture, self.clock)
        self.pending = dict(id=decision, generation=self.generation, future=future,
                            started=started, obs=obs)

    def _check_worker(self):
        job = self.pending
        now = self.clock()
        expired = now >= job["started"] + 2.
        if not expired and not job["future"].done():
            return
        self.pending = None
        self.budget.release(job["id"])
        outcome = job["future"].result() if job["future"].done() else None
        if outcome and outcome.error == "WORKER_EXIT_UNCONFIRMED":
            self.fatal(outcome.error)
            return
        if outcome and outcome.error == "DECISION_TIMEOUT":
            self.log("DECISION_TIMEOUT", decision_id=job["id"], elapsed_s=now-job["started"],
                     worker_exit_s=outcome.stopped_at-job["started"], worker_exit_confirmed=True)
            self._unusable("DECISION_TIMEOUT", job["id"])
            return
        if expired:
            self._discard_worker(job)
            self.log("DECISION_TIMEOUT", decision_id=job["id"], elapsed_s=now-job["started"])
            self._unusable("DECISION_TIMEOUT", job["id"])
            return
        obs = job["obs"]
        if job["generation"] != self.generation:
            self.log("OLD_GENERATION", decision_id=job["id"])
            return
        self.log("SCORE_FINISHED", decision_id=job["id"], observation_id=obs["observation_id"],
                 capture_wall_monotonic_s=obs["capture_wall_monotonic_s"],
                 started_at=outcome.started, submitted_at=job["started"], error=outcome.error,
                 finished_at=outcome.finished, elapsed_s=now-job["started"],
                 age_at_entry_s=outcome.started - obs["capture_wall_monotonic_s"])
        if outcome.error == "INFERENCE_FAILED":
            self._help(outcome.error)
        elif not fresh(obs["capture_wall_monotonic_s"], outcome.started):
            self._unusable("STALE_AT_INFERENCE", job["id"])
        elif outcome.error or not fresh(obs["capture_wall_monotonic_s"], self.clock()):
            self._unusable(outcome.error or "STALE_RESULT", job["id"])
        else:
            finding = self.monitor.observe_score(self.t.task_id, self.generation, obs["phase"],
                                                 obs["frame_id"], obs["sim_time_s"], outcome.raw)
            self._decide(obs, finding, job["id"])

    def _decide(self, obs, finding, decision):
        self.log("FINDING", decision_id=decision, observation_id=obs["observation_id"],
                 method=self.detector.method, **asdict(finding))
        if finding.status == "UNKNOWN":
            self.t.clear.clear()
            self.t.goal.clear()
            if finding.reason != "WINDOW_WARMUP":
                self._help(finding.reason)
            return
        t = self.t
        now = obs["sim_time_s"]
        if finding.status == "NORMAL":
            if obs["expected_hold"] and obs.get("hold", {}).get("status") == "NOT_HELD":
                self._help("CONFLICT_OR_HOLD_UNCONFIRMED")
                return
            t.unusable = 0
        if self.verifying:
            if (now <= self.verifying["finish_sim_s"] or obs["phase"] != self.verifying["phase"]
                    or not self._held(obs) or finding.status != "NORMAL"):
                self.t.recovery = "UNCONFIRMED"
                self._help("CONFLICT_OR_HOLD_UNCONFIRMED")
                return
            if t.clear.add(now, .2, 3):
                t.recovery = "HELD"
                self.verifying = None
                self._invalidate(revoke=False)
                self._transition("RUNNING", "LOCAL_HOLD_ONLY", "AUTO")
                self.log("RECOVERY_VERIFIED", evidence=obs["hold"], decision_id=decision)
            return
        if self.preflight:
            if self._conflicting_hold(obs) and finding.status == "ANOMALY":
                self._help("CONFLICT_OR_HOLD_UNCONFIRMED")
                return
            if (finding.status != "ANOMALY" or obs["phase"] != self.preflight["phase"]
                    or obs["capture_wall_monotonic_s"] <= self.preflight["captured"]):
                self._help("ALERT_NOT_RECONFIRMED")
                return
            if not fresh(self.proof_at, self.clock()) and not self.preflight.get("renewed"):
                # The refreshed anomaly is evidence, never authority. Renew the
                # stop barrier once and require another observation in that generation.
                self.preflight.update(renewed=True, captured=obs["capture_wall_monotonic_s"])
                self.log("PREFLIGHT_RENEWAL", recovery_request_id=self.preflight["id"],
                         superseded_observation_id=obs["observation_id"])
                self._halt("RENEW_RECOVERY_PROOF")
                return
            self._authorize("RECOVERY", obs, decision)
            return
        if finding.status == "ANOMALY":
            if self._conflicting_hold(obs):
                self._help("CONFLICT_OR_HOLD_UNCONFIRMED")
            elif t.attempts >= self.profile.attempts or not self.profile.recovery:
                self._help("NO_RECOVERY_AVAILABLE")
            else:
                self.preflight = dict(id=decision, phase=obs["phase"],
                                      captured=obs["capture_wall_monotonic_s"])
                self._transition("RECOVERING", "RECHECK_REQUIRED")
                self._halt("RECOVERY_PREFLIGHT")
            return
        if obs.get("goal_visible") is True:
            t.clear.clear()
            if not goal_matches(obs, t.stages, self.caps["stages"]):
                t.goal.clear()
                self.log("GOAL_UNCONFIRMED", decision_id=decision)
            elif t.goal.add(now, 1., 11):
                self.finishing = True
                self._halt("VERIFY_COMPLETION")
            return
        t.goal.clear()
        if obs.get("deviation_clear") is not True:
            self._help("DEVIATION_UNRESOLVED")
        elif t.clear.add(now, .2, 3, (obs["stage"], obs["phase"])):
            if t.state == "RECOVERING":
                self._transition("RUNNING", "DEVIATION_CLEARED", "AUTO")
                self.log("RECOVERY_CLEARED", decision_id=decision)
                return
            self._authorize("NORMAL", obs, decision)

    @staticmethod
    def _conflicting_hold(obs):
        hold = obs.get("hold")
        return isinstance(hold, dict) and hold.get("status") == "HELD"

    def _held(self, obs):
        hold = obs.get("hold")
        if not isinstance(hold, dict):
            return False
        return (hold.get("status") == "HELD"
                and hold.get("observation_id") == obs["observation_id"]
                and text_id(hold.get("evidence_ref"))
                and (hold.get("source") == "camera_gripper"
                     or (self.profile.allow_geometry and hold.get("source") == "geometry_diagnostic")))

    def _authorize(self, op, obs, decision):
        t = self.t
        proposal = obs.get("proposal")
        problem = proposal_error(proposal, op, obs, self.caps, self.profile)
        if op == "ADJUST" and (not self.adjustment or
                               (not problem and proposal.get("adjustment_id") != self.adjustment)):
            problem = "ADJUSTMENT_MISMATCH"
        if op == "NORMAL":
            i = len(t.stages)
            if i >= len(self.caps["stages"]) or self.caps["stages"][i] != obs["stage"]:
                problem = "STAGE_MISMATCH"
        if op == "RECOVERY":
            if t.attempts >= self.profile.attempts or not self.profile.recovery:
                problem = "NO_RECOVERY_AVAILABLE"
            if self.stop != "CONFIRMED" or not fresh(self.proof_at, self.clock()):
                problem = "PREFLIGHT_REST_EXPIRED"
        if self.stop not in ("CONFIRMED", "NOT_REQUESTED") or self.halt:
            problem = "REST_PENDING"
        if problem:
            self._help(problem)
            return
        capture = obs["capture_wall_monotonic_s"]
        if not fresh(capture, self.clock()):
            self._unusable("STALE_AT_ACCEPTANCE", decision)
            return
        if t.used_sim_s + proposal["duration_sim_s"] > self.profile.max_active_s:
            self.fatal("TIME_EXHAUSTED")
            return
        order = self._order(op, observation_id=obs["observation_id"], decision_id=decision,
                            clock_domain=self.caps["clock_domain"], capture_wall_monotonic_s=capture,
                            valid_until_wall_s=capture+1., stage=obs["stage"], phase=obs["phase"],
                            proposal_ref=proposal["proposal_ref"], authorization_id=uid(),
                            proof_id=self.proof,
                            duration_sim_s=proposal["duration_sim_s"],
                            max_wall_s=proposal["max_wall_s"])
        if not self.budget.reserve(order["command_id"], proposal["max_wall_s"], self.clock()):
            self.fatal("COST_RESERVATION_FAILED")
            return
        if op == "RECOVERY":
            t.attempts += 1
            t.authority, t.reason = "AUTO", "RECOVERY_ACCEPTED"
            order.update(attempt=t.attempts, recovery_request_id=self.preflight["id"],
                         policy="fixed_diagnostic", conditional_full_task_success=None)
        if op == "ADJUST":
            order["adjustment_id"], self.adjustment = self.adjustment, None
        self.accepted = order
        self.log("ORDER_ACCEPTED", order=order, attempts=t.attempts)

    def _dispatch(self):
        order = self.accepted
        # Commit an intent to send while cancellation still wins. If storage
        # became read-only after ORDER_ACCEPTED, failure here must precede IO.
        # This event alone is never evidence of delivery or grounds for retry.
        self.log("DISPATCH_PREPARED", command_id=order["command_id"],
                 decision_id=order["decision_id"])
        self.watchdog()
        if self.accepted is not order:
            return
        op, now = order["operation"], self.clock()
        state, authority = {"NORMAL": ("RUNNING", "AUTO"), "ADJUST": ("ASSISTING", "MANUAL"),
                            "RECOVERY": ("RECOVERING", "AUTO")}[op]
        t = self.t
        if (self.lost or self.broken or self.halt or self.inflight or self.validation
                or self.stop not in ("CONFIRMED", "NOT_REQUESTED")
                or (t.state, t.authority) != (state, authority)
                or (order["task_id"], order["control_generation"]) != (t.task_id, self.generation)):
            self._help("AUTHORITY_REVOKED")
            return
        if (t.used_sim_s + order["duration_sim_s"] > self.profile.max_active_s
                or self.budget.remaining(t, now)["cost_usd"] < sum(self.budget.outstanding.values())):
            self.fatal("BUDGET_EXHAUSTED")
            return
        if not fresh(order["capture_wall_monotonic_s"], now):
            self.accepted = None
            self.budget.release(order["command_id"])
            if op == "NORMAL":
                self._unusable("STALE_AT_DISPATCH", order["decision_id"])
            else:
                self._help("STALE_AT_DISPATCH")
            return
        if self.stop == "CONFIRMED":
            if not self.proof or order["proof_id"] != self.proof:
                self._help("REST_EXPIRED")
                return
            if not fresh(self.proof_at, now):
                if op == "NORMAL":
                    self._renew_normal_proof()
                else:
                    self._help("REST_EXPIRED")
                return
        self.inflight, self.accepted = order, None
        self._unsettled = {"previous_command_id": self.last_command, "operation": op}
        self.last_command, self.stop = order["command_id"], "NOT_REQUESTED"
        self.proof = None
        self.command_deadline = now + order["max_wall_s"]
        if op == "RECOVERY":
            t.recovery, t.reason = "CHECK_PENDING", "EXECUTING_RECOVERY"
        t.unusable = 0
        if not self._send(order):
            return
        self.log("ORDER_SENT", order=order, age_at_dispatch_s=now-order["capture_wall_monotonic_s"])

    def _send(self, order):
        try:
            self._transmit(order)
        except Exception:
            self.fatal("ADAPTER_DISCONNECTED", disconnected=True)
            return False
        return True

    def drive(self):
        self._audit_late()
        if self.broken or self.lost or self.halt or self.stop == "UNCONFIRMED":
            return
        if self.pending:
            self._check_worker()
            return
        if self.accepted:
            self._dispatch()
            return
        if self.inflight:
            return
        if self.acquisition:
            if self.clock() - self.acquisition["requested_at"] > 1.:
                self.acquisition = None
                if self.validation:
                    self._validation_failure("ACQUISITION_TIMEOUT")
                elif self.adjustment:
                    self._help("ACQUISITION_TIMEOUT")
                else:
                    self._unusable("ACQUISITION_TIMEOUT", uid())
            return
        if not (self.validation or self.adjustment or self.t.state in ACTIVE):
            return
        purpose = (self.validation or ("ADJUST" if self.adjustment else
                                      "VERIFY" if self.verifying else
                                      "PREFLIGHT" if self.preflight else "MONITOR"))
        order = self._order("OBSERVE", purpose=purpose, requested_at=self.clock(),
                            adjustment_id=self.adjustment)
        self.acquisition = order
        self._send(order)
