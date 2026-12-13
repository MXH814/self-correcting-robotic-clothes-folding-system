"""T10/T11 contract rehearsal. Every candidate below is an intentionally synthetic fixture."""
import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from a3.core.approval import Release, audit_splits
from a3.core.demo import Lab
from a3.core.detectors import fixture_detector, identity
from a3.core.fixtures import REVIEWER, intent


def manifest():
    return [dict(split=name, garment="garment-"+name, trial_id="trial-"+name,
                 lineage="series-"+name, trajectory_sha256=identity(name),
                 tuning=name == "validation") for name in ("train", "validation", "sealed_test")]


def release(name="release-A", **changes):
    detector = replace(fixture_detector(), method=name)
    evidence = dict(metadata_sha256=identity(detector.metadata()), weights_sha256=identity(name),
                    train_receipt=identity("fit"), validation_receipt=identity("validate"),
                    final_receipt=identity("test"), manifest=manifest(), trained=True,
                    validation_passed=True, sealed_passed=True, sealed_uses=1)
    evidence.update(changes)
    return Release(detector, json.dumps(evidence), identity(evidence))


class ApprovalTests(unittest.TestCase):
    def test_cross_split_leaks_even_when_trial_ids_changed(self):
        self.assertEqual(audit_splits(manifest()), [])
        for field in ("garment", "trial_id", "lineage", "trajectory_sha256"):
            rows = manifest()
            rows[2][field] = rows[0][field]
            self.assertIn("CROSS_SPLIT_" + field.upper(), audit_splits(rows))
        rows = manifest()
        rows[2]["tuning"] = True
        self.assertIn("TUNING_SCOPE", audit_splits(rows))
        self.assertIn("MISSING_SEALED_TEST", audit_splits(rows[:2]))

    def test_rejection_preserves_active_and_cannot_overwrite_snapshot(self):
        good = release()
        for broken in (release(trained=False), release(validation_passed=False),
                       release(sealed_passed=False), release(sealed_uses=2),
                       release(final_receipt=""), release(manifest=[]),
                       replace(release(), evidence_sha256="f"*64)):
            with self.subTest(key=broken.key), Lab(releases=[good, broken]) as x:
                with self.assertRaises(PermissionError):
                    x.e.change_model(x.user, good.key)
                self.assertTrue(x.e.change_model(REVIEWER, good.key)["accepted"])
                denied = x.e.change_model(REVIEWER, broken.key)
                self.assertFalse(denied["accepted"])
                self.assertEqual(denied["active"], good.key)
                x.start()
                self.assertEqual(x.record()["events"][0]["details"]["release"], good.key)

    def test_no_activation_when_start_is_queued_live_paused_or_stop_unresolved(self):
        candidate = release()
        with Lab(releases=[candidate]) as x:
            x.submit(intent({}, "START", profile_version="shirt-1", prepared=True))
            for _ in range(3):
                self.assertFalse(x.e.change_model(REVIEWER, candidate.key)["accepted"])
                x.step()
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            self.assertFalse(x.e.change_model(REVIEWER, candidate.key)["accepted"])
            x.a.auto_rest = False
            x.command("TERMINATE")
            x.step(23)
            self.assertEqual(x.view()["stop"], "UNCONFIRMED")
            self.assertEqual(x.e.change_model(REVIEWER, candidate.key)["reason_code"], "REST_REQUIRED")

    def test_rollback_provenance_snapshot_and_restart(self):
        a, b = release(), release("release-B")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "registry.sqlite3"
            with Lab(releases=[a, b], db=path) as x:
                x.e.change_model(REVIEWER, a.key)
                x.start()
                task = x.wait("COMPLETED")["task_id"]
                self.assertEqual(x.view()["method"], a.detector.method)
                x.e.change_model(REVIEWER, b.key)
                self.assertEqual(x.view()["method"], a.detector.method)
                x.start()
                self.assertEqual(x.view()["method"], b.detector.method)
                x.wait("COMPLETED")
                rollback = x.e.change_model(REVIEWER, a.key, action="ROLLBACK")
                self.assertEqual(rollback["previous"], b.key)
                self.assertEqual(rollback["active"], a.key)
                self.assertEqual(x.e.record(x.user, task)["events"][0]["details"]["release"], a.key)
            with Lab(releases=[a, b], db=path) as x:
                x.start()
                self.assertEqual(x.view()["method"], a.detector.method)
            with self.assertRaisesRegex(ValueError, "ACTIVE_RELEASE_UNAVAILABLE"):
                Lab(db=path)

    def test_commit_failure_retains_previous_model(self):
        a, b = release(), release("release-B")
        with Lab(releases=[a, b]) as x:
            x.e.change_model(REVIEWER, a.key)
            x.e._ledger.db.execute("PRAGMA query_only=ON")
            with self.assertRaises(sqlite3.OperationalError):
                x.e.change_model(REVIEWER, b.key)
            self.assertEqual(x.e._catalog.active, a.key)
            self.assertFalse(x.view()["allowed"])
