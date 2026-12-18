"""Trusted application assembly. Never resolve model paths or plugins from a UI payload."""
from dataclasses import dataclass
from pathlib import Path

from .approval import sha
from .detectors import Registry, distance_detector, identity, rnd_detector
from .guards import Profile
from .replay import read, require, trusted_model

PINNED = Path(__file__).resolve().parents[2] / "docs/assignment-3/evidence/ma/p2-replay.json"


def approved(detector, source):
    pinned = {m["method"]: m for m in read(PINNED)["methods"]}
    require(pinned.get(detector.method) == detector.metadata(), "DETECTOR_PROFILE_CHANGED")
    spec = pinned[detector.method]
    return Registry(detector).select(spec["method"], context=spec["context"],
                                     encoder=spec["encoder"], calibration=spec["calibration"],
                                     source=source)


def load_centroids(path):
    artifact = read(path)
    spec = artifact["spec"]
    detector = distance_detector(artifact["centers"], spec["phase_thresholds"],
                                 context=spec["context"], encoder=spec["encoder"],
                                 window=spec["window"], max_gap_s=spec["max_gap_s"])
    require(detector.metadata() == spec, "CENTROID_DIGEST_OR_METADATA_CHANGED")
    return approved(detector, "replay")


def replay_pair(assets, weights, centroids):
    import torch

    from research_tools.detection_encoder import FrozenRGBEncoder

    torch.set_num_threads(1)
    encoder = FrozenRGBEncoder(weights)
    model, meta = trusted_model(assets, encoder)
    rnd = approved(rnd_detector(model, meta), "replay")
    return encoder, (rnd, load_centroids(centroids))


def simulation_options(config):
    """A local, isolated simulator only. A2's frozen RND is replay-only here."""
    if (not isinstance(config, dict) or config.get("mode") != "isolated_simulation"
            or not isinstance(config.get("adapter"), dict)
            or config["adapter"].get("mode") != "isolated_simulation"
            or not isinstance(config.get("profile"), dict)
            or not isinstance(config.get("centroids"), str) or not config["centroids"].strip()):
        raise ValueError("ISOLATED_SIMULATION_CONFIG_REQUIRED")
    try:
        profile = Profile(**config["profile"])
    except TypeError as exc:
        raise ValueError("INVALID_SIMULATION_PROFILE") from exc
    if profile.hourly_usd != 0:
        raise ValueError("PAID_ALLOCATION_NOT_IMPLEMENTED")
    caps = config.get("capabilities_sha256")
    if not sha(caps):
        raise ValueError("PIN_SIMULATOR_CAPABILITIES")
    detector = load_centroids(Path(config["centroids"]))
    return {"source": "simulation", "profile": profile, "detector": detector,
            "expected_capabilities": caps}


def capability_id(caps):
    """Device session changes on a new process, profile and channel identity must not."""
    return identity({k: v for k, v in caps.items() if k != "device_session"})


@dataclass(frozen=True)
class TaskPolicy:
    scope: str = "standard"
    single_trial: bool = False
    fatal_expiry: bool = False
    sensor_before_motion: bool = False
    diagnostic_only: bool = False


# Local assembly chooses these only for pinned capabilities, never from a
# detector name, web request, or a flag supplied by the device.
STANDARD = TaskPolicy()
SLEEVE = TaskPolicy("left_sleeve", single_trial=True, fatal_expiry=True, diagnostic_only=True)
WHOLE = TaskPolicy("whole_garment", single_trial=True, fatal_expiry=True, sensor_before_motion=True)


def task_scope(view):
    """Compatibility for read-only records written before scope was stored."""
    if view.get("source") != "simulation":
        return STANDARD.scope
    if "task_scope" in view:
        return view["task_scope"]
    return {"left-aperture/1": SLEEVE.scope, "pad-contact/1": WHOLE.scope}.get(
        view.get("method"), STANDARD.scope)


def validate_simulation(detector, caps, expected, profile):
    if caps.get("mode") != "isolated_simulation" or expected != capability_id(caps):
        raise ValueError("SIMULATION_CAPABILITIES_MISMATCH")
    if caps.get("adapter_version") == "isaac-fold/1":
        from a3.adapter import fold, sleeve
        if (expected != fold.CAPABILITIES_SHA256 or profile != sleeve.PROFILE
                or caps != fold.capabilities(caps["device_session"]) or detector != fold.fold_detector()):
            raise ValueError("FOLD_PROFILE_MISMATCH")
        return WHOLE
    if caps.get("adapter_version") == "isaac-sleeve/1":
        from a3.adapter.sleeve import CAPABILITIES_SHA256, PROFILE, capabilities, sleeve_detector
        if (expected != CAPABILITIES_SHA256 or profile != PROFILE
                or caps != capabilities(caps["device_session"]) or detector != sleeve_detector()):
            raise ValueError("SLEEVE_PROFILE_MISMATCH")
        return SLEEVE
    if detector.method != "phase-centroid-rms/1":
        raise ValueError("REPLAY_ONLY_OR_UNREGISTERED")
    approved(detector, "simulation")
    return STANDARD
