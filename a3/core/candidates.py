"""T04. Offline DR04 screening of calibrated candidates against independent path receipts.

The deployed diagnostic strategy uses one fixed proposal, without a probability.
No approved learned policy or path verifier is bundled. Nothing here sends orders.
"""
from dataclasses import dataclass

from research_tools.recovery_gate import Context, select_candidate

from .detectors import identity, number
from .guards import text_id


@dataclass(frozen=True)
class Binding:
    task_id: str
    decision_id: str
    observation_id: str
    action_schema: str
    frame_id: str
    representation: str
    units: tuple
    goal: str
    evidence_scope: str


def screen(response, context: Context, binding: Binding, path_receipts):
    """Return only an ID and reason. The coordinator and execution gates still apply."""
    if not isinstance(response, dict) or response.get("schema_version") != "recovery-contract/0.1-draft":
        return None, "INVALID_SCHEMA"
    for field in ("task_id", "decision_id", "observation_id", "goal", "evidence_scope"):
        value = getattr(binding, field)
        if not text_id(value) or response.get(field) != value:
            return None, "DECISION_CONTEXT_MISMATCH"
    if (not all(text_id(k) for k in (binding.action_schema, binding.frame_id, context.profile_version,
                                     context.policy_version, context.calibration_ref,
                                     context.continuation_version, *binding.units))
            or len(binding.units) != len(context.channels)
            or binding.representation not in ("absolute", "delta")
            or type(context.authority) is not bool or type(context.stop_pending) is not bool):
        return None, "MISSING_PROFILE_OR_CALIBRATION"
    proposals = response.get("candidates")
    if not isinstance(proposals, list) or not isinstance(path_receipts, dict):
        return None, "INVALID_SCHEMA"
    if len(proposals) > 8:
        return None, "TOO_MANY_CANDIDATES"
    ids, valid = set(), []
    for c in proposals:
        if not isinstance(c, dict) or not text_id(c.get("candidate_id")) or c["candidate_id"] in ids:
            return None, "INVALID_SCHEMA"
        candidate = c["candidate_id"]
        ids.add(candidate)
        if (c.get("units") != list(binding.units) or c.get("frame_id") != binding.frame_id
                or c.get("action_schema") != binding.action_schema
                or c.get("representation") != binding.representation or c.get("rejection_reasons") != []
                or not isinstance(c.get("values"), list) or not all(number(x) for x in c["values"])
                or not number(c.get("score")) or not number(c.get("prefix_duration_sim_s"))):
            continue
        attestation = path_receipts.get(candidate)
        if not isinstance(attestation, dict):
            continue
        try:
            digest = identity([binding.__dict__, context.generation, context.profile_version, c])
        except (ValueError, TypeError):
            continue
        if (attestation.get("candidate_sha256") != digest
                or not all(attestation.get(k) is True for k in
                           ("path_valid", "speed_valid", "workspace_valid", "continuous"))):
            continue
        valid.append(c)
    return select_candidate(dict(response, candidates=valid), context)
