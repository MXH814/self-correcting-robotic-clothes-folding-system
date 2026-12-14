"""Evidence checks independent of the transport, detector and device."""
from dataclasses import asdict, dataclass

from .detectors import number


SCHEMA = "folding-a3/1"
TERMINAL = frozenset(("FAILED", "COMPLETED", "TERMINATED"))
ACTIVE = frozenset(("RUNNING", "RECOVERING"))
ACTIONS = ("START", "CANCEL_START", "PAUSE", "RESUME", "ASK_HELP", "TAKE_CONTROL",
           "ADJUST", "RETURN", "TERMINATE")
STOP_PRIORITY = ("TERMINATE", "CANCEL_START", "PAUSE", "ASK_HELP", "RETURN")
VISIBLE_FIELDS = frozenset((
    "observation_id", "frame_id", "sim_time_s", "read_sim_time_s", "stage", "phase",
    "expected_hold", "clock_domain", "capture_wall_monotonic_s", "encoder_reference",
    "context_reference", "embedding", "profile_version", "garment", "goal", "confidence",
    "calibrated", "ready", "inside_workspace", "pose_valid", "joints_finite", "queue_empty",
    "segment_active", "deviation_clear", "goal_visible", "grippers_released", "iou",
    "centroid_error_w0", "proposal", "hold", "input_error", "camera_ref", "joint_ref",
    "history_ref",
))


def text_id(x):
    return (isinstance(x, str) and 0 < len(x) <= 160 and x.strip() == x
            and x.isprintable())


def fresh(captured, now):
    return number(captured) and 0 <= captured <= now <= captured + 1.0


@dataclass(frozen=True)
class Profile:
    version: str = "shirt-1"
    garment: str = "TCLC_018"
    goal: str = "fold-tops/1"
    seed: int = 17
    attempts: int = 3
    max_active_s: float = 300.
    hourly_usd: float = 0.0  # Explicit, unbilled local execution only.
    cap_usd: float = 0.25
    max_segment_s: float = 1.
    recovery: bool = True
    allow_geometry: bool = False

    def __post_init__(self):
        if (not all(text_id(v) for v in (self.version, self.garment, self.goal))
                or type(self.seed) is not int or type(self.attempts) is not int
                or not 1 <= self.attempts <= 3 or type(self.recovery) is not bool
                or type(self.allow_geometry) is not bool
                or not number(self.hourly_usd) or self.hourly_usd < 0
                or not all(number(x) and x > 0 for x in
                           (self.max_active_s, self.cap_usd, self.max_segment_s))):
            raise ValueError("INVALID_PROFILE")

    def snapshot(self):
        return asdict(self)


def capabilities_error(caps, profile, source):
    if (not isinstance(caps, dict) or caps.get("schema_version") != SCHEMA
            or caps.get("profile_version") != profile.version or caps.get("source") != source
            or source not in ("synthetic", "simulation")
            or not all(text_id(caps.get(k)) for k in ("device_session", "adapter_version", "clock_domain"))):
        return "INCOMPATIBLE_ADAPTER"
    if not all(caps.get(k) is True for k in
               ("clock_comparable", "can_measure_rest", "queue_visible", "generation_barrier")):
        return "UNSUPPORTED_EVIDENCE"
    if type(caps.get("can_attest_undispatched", False)) is not bool:
        return "INVALID_CAPABILITIES"
    channels = caps.get("channels")
    if (not isinstance(channels, dict) or not channels
            or not all(text_id(k) and unit in ("rad/s", "m/s") for k, unit in channels.items())):
        return "INVALID_CHANNELS"
    if not all(isinstance(caps.get(k), list) and all(text_id(v) for v in caps[k])
               for k in ("operations", "adjustments", "stages")):
        return "INVALID_CAPABILITIES"
    if (not caps["stages"] or not {"OBSERVE", "NORMAL", "HALT"}.issubset(caps["operations"])
            or len(set(caps["stages"])) != len(caps["stages"])
              or len(set(caps["adjustments"])) != len(caps["adjustments"])
            or ("ADJUST" in caps["operations"]) != bool(caps["adjustments"])):
        return "INVALID_CAPABILITIES"
    rules = caps.get("phase_rules")
    if (not isinstance(rules, dict) or set(rules) != set(caps["stages"])
            or not all(isinstance(row, dict) and row and all(
                text_id(phase) and type(hold) is bool for phase, hold in row.items())
                       for row in rules.values())):
        return "INVALID_STAGE_PROFILE"
    return None


def supports_cancellation_proof(caps):
    return caps.get("source") == "synthetic" and caps.get("can_attest_undispatched") is True


def rest_error(msg, halt, caps, now):
    """Check actual sample times, identity, queue, barrier and last dispatch.

    Order identity and the control generation have already been checked by Engine.
    Units are part of the frozen channel profile. No aggregate 'stopped' flag.
    """
    expected = halt["last_command_id"]
    if "undispatched_command_id" in msg:
        # Only the negotiated software sink can attest that the barrier
        # cancelled the single outstanding command before its first dispatch.
        # An older last_command_id by itself is never evidence of cancellation.
        if (not supports_cancellation_proof(caps)
                or not text_id(expected) or msg["undispatched_command_id"] != expected
                or "previous_command_id" not in halt or halt["previous_command_id"] == expected):
            return "REST_IDENTITY"
        expected = halt["previous_command_id"]
        if expected is not None and not text_id(expected):
            return "REST_IDENTITY"
    if (msg.get("stop_request_id") != halt["stop_request_id"]
            or msg.get("command_id") != halt["command_id"]
            or "last_command_id" not in msg or msg["last_command_id"] != expected
            or msg.get("clock_domain") != caps["clock_domain"]):
        return "REST_IDENTITY"
    if not fresh(halt["accepted_at"], now):
        return "REST_TIMEOUT"
    if (msg.get("queue_empty") is not True or msg.get("segment_active") is not False
            or msg.get("barrier_installed") is not True):
        return "REST_QUEUE_OR_BARRIER"
    samples = msg.get("samples")
    if not isinstance(samples, list) or not 6 <= len(samples) <= 512:
        return "REST_COUNT"
    first = previous = None
    for sample in samples:
        if not isinstance(sample, dict):
            return "REST_SAMPLE"
        t, values = sample.get("wall_s"), sample.get("velocities")
        if (not number(t) or not halt["accepted_at"] <= t <= now
                or (previous is not None and not 0 < t - previous <= .020000001)):
            return "REST_TIME"
        if first is None:
            first = t
        previous = t
        if not isinstance(values, dict) or values.keys() != caps["channels"].keys():
            return "REST_CHANNELS"
        for k, unit in caps["channels"].items():
            limit = .01 if unit == "rad/s" else .005
            if not number(values[k]) or abs(values[k]) > limit:
                return "REST_MOTION"
    if previous - first < .099999999:
        return "REST_SPAN"
    return None


def scene_error(obs, profile):
    """DR01/DR05 checks from the adapter's registered scene profile."""
    if not obs.keys() <= VISIBLE_FIELDS:
        return "UNDECLARED_OBSERVATION_FIELD"
    if "hold" in obs:
        hold = obs["hold"]
        if (not isinstance(hold, dict) or not hold.keys() <= {
                "observation_id", "status", "source", "evidence_ref"}
                or not text_id(hold.get("observation_id")) or not text_id(hold.get("evidence_ref"))
                or hold.get("status") not in ("HELD", "NOT_HELD", "UNKNOWN")):
            return "INVALID_HOLD_EVIDENCE"
        if hold.get("source") != "camera_gripper" and not (
                profile.allow_geometry and hold.get("source") == "geometry_diagnostic"):
            return "UNDECLARED_HOLD_SOURCE"
        if hold["status"] == "UNKNOWN":
            return "HOLD_UNKNOWN"
    if (obs.get("profile_version") != profile.version or obs.get("garment") != profile.garment
            or obs.get("goal") != profile.goal):
        return "SCENE_MISMATCH"
    if not number(obs.get("confidence")) or not 0.8 <= obs["confidence"] <= 1.:
        return "LOW_CONFIDENCE"
    for key in ("calibrated", "inside_workspace", "pose_valid", "joints_finite",
                "ready", "queue_empty"):
        if obs.get(key) is not True:
            return key.upper() + "_REQUIRED"
    if obs.get("segment_active") is not False:
        return "SEGMENT_BUSY"
    return None


def observation_error(obs, caps, now):
    if (not text_id(obs.get("observation_id")) or not text_id(obs.get("frame_id"))
            or obs.get("clock_domain") != caps["clock_domain"]
            or not text_id(obs.get("phase")) or obs.get("stage") not in caps["stages"]
            or type(obs.get("expected_hold")) is not bool):
        return "OBSERVATION_SCHEMA"
    if caps["phase_rules"][obs["stage"]].get(obs["phase"]) != obs["expected_hold"]:
        return "UNEXPECTED_PHASE"
    captured, rendered, read = (obs.get(k) for k in
                                ("capture_wall_monotonic_s", "sim_time_s", "read_sim_time_s"))
    if not fresh(captured, now):
        return "STALE_OBSERVATION"
    if not number(read) or not number(rendered) or not 0 <= rendered <= read <= rendered + 1:
        return "INVALID_SIM_TIME"
    return None


def proposal_error(proposal, operation, obs, caps, profile):
    """The adapter resolves an opaque reference, never raw coordinates from UI."""
    if operation not in caps["operations"]:
        return "UNSUPPORTED_OPERATION"
    if (not isinstance(proposal, dict) or not text_id(proposal.get("proposal_ref"))
            or not proposal.keys() <= {"proposal_ref", "profile_version", "observation_id", "operation",
                                       "adjustment_id", "duration_sim_s", "max_wall_s", "bounds_checked",
                                       "path_checked", "speed_checked", "preconditions_met"}
            or proposal.get("operation") != operation
            or proposal.get("observation_id") != obs.get("observation_id")
            or proposal.get("profile_version") != profile.version
            or not number(proposal.get("duration_sim_s"))
            or not 0 < proposal["duration_sim_s"] <= profile.max_segment_s
            or not number(proposal.get("max_wall_s")) or not 0 < proposal["max_wall_s"] <= 60.
            or not all(proposal.get(k) is True for k in
                       ("bounds_checked", "path_checked", "speed_checked", "preconditions_met"))):
        return "INVALID_PROPOSAL"
    return None


class StableWindow:
    """Continuous evidence, not the sum of disconnected good periods."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.context = None
        self.start = self.last = None
        self.count = 0

    def add(self, t, span, count, context=None):
        if self.context != context or self.last is None or not 0 < t - self.last <= .100001:
            self.context = context
            self.start, self.count = t, 0
        self.count += 1
        self.last = t
        return self.count >= count and t - self.start >= span - 1e-6


def goal_matches(obs, stages, required):
    return (stages == required and obs.get("grippers_released") is True
            and obs.get("expected_hold") is False and obs.get("deviation_clear") is True
            and number(obs.get("iou")) and .85 <= obs["iou"] <= 1.
            and number(obs.get("centroid_error_w0")) and 0 <= obs["centroid_error_w0"] <= .05)
