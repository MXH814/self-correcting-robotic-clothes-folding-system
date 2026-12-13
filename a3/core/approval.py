"""T10/T11 admission contract. Only trusted application code can install a release.

These checks establish consistency of reviewed receipts, not the truth of a
reviewer's assertions. The current catalog is empty in the delivered app.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .detectors import Detector, identity
from .guards import text_id

SPLITS = ("train", "validation", "sealed_test")


def sha(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def audit_splits(rows):
    """Metadata only. Do not open labels or move source artifacts during an audit."""
    errors, seen, split_names = set(), {}, set()
    for row in rows:
        if not isinstance(row, dict) or row.get("split") not in SPLITS:
            errors.add("UNKNOWN_SPLIT")
            continue
        split = row["split"]
        split_names.add(split)
        for name in ("garment", "trial_id", "lineage", "trajectory_sha256"):
            value = row.get(name)
            if not text_id(value) or (name.endswith("sha256") and not sha(value)):
                errors.add("INVALID_" + name.upper())
                continue
            key = name, value
            if key in seen and seen[key] != split:
                errors.add("CROSS_SPLIT_" + name.upper())
            elif key in seen and name in ("trial_id", "trajectory_sha256"):
                errors.add("DUPLICATE_" + name.upper())
            seen[key] = split
        if type(row.get("tuning")) is not bool or (row["tuning"] and split != "validation"):
            errors.add("TUNING_SCOPE")
    for required in set(SPLITS) - split_names:
        errors.add("MISSING_" + required.upper())
    return sorted(errors)


@dataclass(frozen=True)
class Release:
    """Bind the implementation, version, and external evidence digests before control begins."""
    detector: Detector
    evidence_json: str
    evidence_sha256: str

    @property
    def key(self):
        return identity([self.detector.metadata(), self.evidence_sha256])

    def issue(self, base):
        d = self.detector
        if (base.context != d.context or base.encoder != d.encoder or base.dimensions != d.dimensions
                or set(dict(base.thresholds)) != set(dict(d.thresholds))
                or d.synthetic_only != base.synthetic_only):
            return "INCOMPATIBLE_RELEASE"
        try:
            evidence = json.loads(self.evidence_json)
            if not isinstance(evidence, dict) or identity(evidence) != self.evidence_sha256:
                return "RELEASE_DIGEST_MISMATCH"
        except (TypeError, ValueError):
            return "INVALID_RELEASE"
        if (evidence.get("metadata_sha256") != identity(d.metadata())
                or any(not sha(evidence.get(k)) for k in
                       ("weights_sha256", "train_receipt", "validation_receipt", "final_receipt"))
                or len({evidence[k] for k in ("train_receipt", "validation_receipt",
                                              "final_receipt")}) != 3):
            return "INCOMPLETE_RECEIPTS"
        if (not isinstance(evidence.get("manifest"), list) or audit_splits(evidence["manifest"])
                or evidence.get("trained") is not True or evidence.get("validation_passed") is not True
                or evidence.get("sealed_passed") is not True
                or type(evidence.get("sealed_uses")) is not int or evidence["sealed_uses"] != 1):
            return "MODEL_GATE_FAILED"
        return None


class Catalog:
    """Selection is transactional and only affects the next start, including after restart."""

    def __init__(self, ledger, base, releases, source):
        self.ledger, self.base, self.source = ledger, base, source
        self.candidates = {}
        for candidate in releases:
            if candidate.key in self.candidates:
                raise ValueError("DUPLICATE_RELEASE")
            self.candidates[candidate.key] = candidate
        self.issues = {k: d.issue(base) for k, d in self.candidates.items()}
        db = ledger.db
        db.execute("""CREATE TABLE IF NOT EXISTS model_history(
                    sequence INTEGER PRIMARY KEY, prior TEXT, requested TEXT, actor TEXT,
                    utc TEXT, action TEXT, reason TEXT)""")
        row = db.execute("""SELECT requested,prior FROM model_history
                          WHERE reason='ACCEPTED' ORDER BY sequence DESC LIMIT 1""").fetchone()
        self.active, self.prior = row or (None, None)
        if self.active and self.issue(self.active):
            raise ValueError("ACTIVE_RELEASE_UNAVAILABLE")

    def issue(self, key):
        if key not in self.candidates:
            return "UNKNOWN_RELEASE"
        # A real simulator needs reviewed asset loading and a production registry.
        if self.source != "synthetic" or not self.base.synthetic_only:
            return "LIVE_ACTIVATION_UNAVAILABLE"
        return self.issues[key]

    def selected(self):
        return self.candidates[self.active].detector if self.active else self.base

    def decide(self, principal, key, action, blocked):
        if not text_id(key) or action not in ("ACTIVATE", "ROLLBACK"):
            raise ValueError("INVALID_MODEL_ACTION")
        issue = blocked or self.issue(key)
        if not issue and action == "ROLLBACK" and key != self.prior:
            issue = "NOT_PREVIOUS_RELEASE"
        if not issue and key == self.active:
            issue = "ALREADY_ACTIVE"
        prior = self.active
        db = self.ledger.db
        with db:
            db.execute("""INSERT INTO model_history(prior,requested,actor,utc,action,reason)
                          VALUES(?,?,?,?,?,?)""",
                       (prior, key, identity(principal["user_id"]), datetime.now(timezone.utc).isoformat(),
                        action, issue or "ACCEPTED"))
        if not issue:
            self.active, self.prior = key, prior
        return dict(accepted=not issue, reason_code=issue, active=self.active, previous=prior)
