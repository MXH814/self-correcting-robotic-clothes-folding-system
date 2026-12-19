"""A separate capability for the pinned, simulated two-pad folding rig."""
from .sleeve import ASSETS, Link as SleeveLink, capabilities as sleeve_caps, displacement
from a3.core.detectors import Detector, identity

VERSION = "isaac-fold/1"
STAGES = ("LEFT", "RIGHT", "FINISH")
RIG_FILES = dict(ASSETS, **{
    "Env_Config/Robot/DexRight_Ur10e.py":
        "fc6ff335b90905da8d5cb41a69de2e260fe154090db3b857bd30da560841e2ed",
})
CAPABILITIES_SHA256 = "37c709432500492dbf7c8c981222704da1f2fa40750c9ccce91df6302119287c"


def fold_detector():
    return Detector("pad-contact/1", identity([VERSION, .20, "contact", "below"]),
                    "TCLC_018/pads", "measured-pad-contact/1", 1,
                    tuple((stage+"_HOLD", .20) for stage in STAGES), 1, .101,
                    displacement, direction="below")


def capabilities(session):
    rules = {s: {s+"_HOLD": True, "OTHER": False, "RELEASE": False} for s in STAGES}
    return dict(sleeve_caps(session), adapter_version=VERSION, stages=list(STAGES),
                phase_rules=rules, assets=RIG_FILES.copy(), detector=fold_detector().metadata(),
                grasp_model="kinematic-pad/1", target="TCLC_018/torso-half/1")


class Link(SleeveLink):
    expected_caps = staticmethod(capabilities)
