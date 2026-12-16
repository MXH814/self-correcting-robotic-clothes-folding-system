"""Direct calls against disposable fixture ledgers. No HTTP or real records."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from a3.core.demo import Lab
from a3.core.fixtures import REVIEWER, intent
from a3.core.guards import Profile


def finish(lab):
    lab.start()
    return lab.wait("COMPLETED", "CONFIRMED")["task_id"]


def accepted(lab, task):
    events = lab.e.record(lab.user, task)["events"]
    return next(e["details"] for e in events if e["event"] == "VALIDATION_ACCEPTED")


class SettingsTests(unittest.TestCase):
    def test_versions_are_frozen_for_each_task_and_survive_restart(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test.db"
            with Lab(db=path) as x:
                a = finish(x)
                before = x.view()
                new = x.e.save_settings(
                    REVIEWER, expected_revision=0, changes={"attempts": 2, "max_active_s": 90, "cap_usd": 0.1}
                )
                self.assertEqual(new["revision"], 1)
                new["profile"]["attempts"] = 3
                self.assertEqual(x.view(), before)
                self.assertEqual(x.e.settings(REVIEWER)["profile"]["attempts"], 2)
                b = finish(x)
                self.assertEqual(accepted(x, a)["settings_revision"], 0)
                self.assertEqual(accepted(x, a)["profile"]["attempts"], 3)
                self.assertEqual(accepted(x, b)["settings_revision"], 1)
                self.assertEqual(x.view()["remaining"]["attempts"], 2)
            with Lab(db=path) as x:
                self.assertEqual(x.e.settings(REVIEWER)["revision"], 1)
                self.assertEqual(accepted(x, finish(x))["profile"]["max_active_s"], 90)
                with self.assertRaisesRegex(ValueError, "STALE_SETTINGS"):
                    x.e.save_settings(REVIEWER, expected_revision=0, changes={"attempts": 1})
            with self.assertRaisesRegex(ValueError, "PROFILE_BINDING_CHANGED"):
                Lab(db=path, profile=Profile(attempts=1))

    def test_households_and_bad_values_have_no_effect(self):
        with Lab(profile=Profile(attempts=1)) as x:
            with self.assertRaises(PermissionError):
                x.e.settings(x.user)
            with self.assertRaises(PermissionError):
                x.e.save_settings(x.user, expected_revision=0, changes={"max_active_s": 90})
            for change in (
                {"attempts": 2},
                {"attempts": True},
                {"max_active_s": float("nan")},
                {"cap_usd": 0.26},
                {"max_segment_s": 0},
                {"max_active_s": 0.2},
                {"garment": "other"},
                {"allow_geometry": True},
                {"recovery": 1},
                {"hourly_usd": 1},
                {"version": "new"},
                {"attempts": 1},
                {},
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    x.e.save_settings(REVIEWER, expected_revision=0, changes=change)
            self.assertEqual(x.e.settings(REVIEWER)["revision"], 0)

    def test_pending_start_live_task_and_unconfirmed_rest_block_save(self):
        with Lab() as x:
            x.submit(intent(x.view(), "START", profile_version="shirt-1", prepared=True))
            with self.assertRaisesRegex(ValueError, "TASK_OR_START_PENDING"):
                x.e.save_settings(REVIEWER, expected_revision=0, changes={"attempts": 1})
            x.wait("RUNNING")
            with self.assertRaises(ValueError):
                x.e.save_settings(REVIEWER, expected_revision=0, changes={"attempts": 1})
        with Lab("C") as x:
            x.start()
            x.wait("FAILED", "UNCONFIRMED")
            with self.assertRaisesRegex(ValueError, "REST_REQUIRED"):
                x.e.save_settings(REVIEWER, expected_revision=0, changes={"recovery": False})

    def test_failed_save_leaves_old_settings_and_locks_runtime(self):
        with Lab() as x:
            x.e._ledger.db.execute("PRAGMA query_only=ON")
            with self.assertRaises(sqlite3.Error):
                x.e.save_settings(REVIEWER, expected_revision=0, changes={"attempts": 2})
            self.assertEqual(x.e._settings.version, 0)
            self.assertTrue(x.e._rt.broken)


class RemovalTests(unittest.TestCase):
    def test_owner_removal_rejects_replay_and_preserves_idempotency_and_generation(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test.db"
            with Lab(db=path) as x:
                task = finish(x)
                request = x.inputs[0]["intent"]
                generation = x.view()["control_generation"]
                original = x.record()
            with Lab(db=path) as x:
                preview = x.e.preview_removal(x.user, task)
                self.assertEqual(x.e.record(x.user, task), original)
                result = x.e.confirm_removal(x.user, task, preview["confirmation"])
                self.assertEqual(result["events"], len(original["events"]))
                with self.assertRaises(PermissionError):
                    x.e.record(x.user, task)
                with self.assertRaises(PermissionError):
                    x.e.confirm_removal(x.user, task, preview["confirmation"])
                self.assertFalse(any(e["task_id"] == task for e in x.e.snapshot(x.user)["events"]))
                self.assertEqual(x.submit(request)["disposition"], "DUPLICATE")
                self.assertFalse(x.a.executed)
                audit = x.e._ledger.db.execute("SELECT * FROM removal_audit").fetchall()
                self.assertEqual(len(audit), 1)
                self.assertNotIn(task, str(audit))
                self.assertNotIn(x.user["user_id"], str(audit))
                self.assertEqual(audit[0][-1], "COMPLETED")
            with Lab(db=path) as x:
                self.assertGreater(x.view()["control_generation"], generation)
                with self.assertRaises(PermissionError):
                    x.e.record(x.user, task)
                self.assertEqual(x.submit(request)["disposition"], "DUPLICATE")
                self.assertFalse(x.a.executed)

    def test_only_historical_owner_data_and_only_the_issuing_session(self):
        with Lab() as x:
            a = finish(x)
            with self.assertRaisesRegex(ValueError, "RECORD_IN_USE"):
                x.e.preview_removal(x.user, a)
            finish(x)
            for who in (REVIEWER, dict(x.user, user_id="other"), {}):
                with self.assertRaises(PermissionError):
                    x.e.preview_removal(who, a)
            ticket = x.e.preview_removal(x.user, a)["confirmation"]
            with self.assertRaises(PermissionError):
                x.e.confirm_removal(dict(x.user, session_id="new"), a, ticket)
            x.e.disconnect(x.user)
            with self.assertRaises(PermissionError):
                x.e.confirm_removal(x.user, a, ticket)

    def test_expired_wrong_and_replaced_confirmations(self):
        with Lab() as x:
            a = finish(x)
            finish(x)
            old = x.e.preview_removal(x.user, a)["confirmation"]
            current = x.e.preview_removal(x.user, a)["confirmation"]
            for code in (old, current, None, "错误"):
                with self.assertRaises(PermissionError):
                    x.e.confirm_removal(x.user, a, code)
            token = x.e.preview_removal(x.user, a)["confirmation"]
            x.step(n=121, dt=0.5)
            with self.assertRaises(PermissionError):
                x.e.confirm_removal(x.user, a, token)
            self.assertTrue(x.e.record(x.user, a)["events"])

    def test_pending_or_active_new_task_blocks_removal(self):
        with Lab() as x:
            task = finish(x)
            finish(x)
            token = x.e.preview_removal(x.user, task)["confirmation"]
            x.submit(intent(x.view(), "START", profile_version="shirt-1", prepared=True))
            with self.assertRaisesRegex(ValueError, "TASK_OR_START_PENDING"):
                x.e.confirm_removal(x.user, task, token)
            x.wait("RUNNING")
            with self.assertRaises(ValueError):
                x.e.confirm_removal(x.user, task, token)
            self.assertTrue(x.e.record(x.user, task)["events"])

    def test_new_evaluation_after_preview_is_a_live_reference(self):
        with Lab() as x:
            a = finish(x)
            finish(x)
            token = x.e.preview_removal(x.user, a)["confirmation"]
            x.e.append_evaluation(
                REVIEWER, a, quality="NOT_ASSESSED", reason="pending", evidence_ref="fixture"
            )
            with self.assertRaisesRegex(ValueError, "RECORD_REFERENCED"):
                x.e.confirm_removal(x.user, a, token)
            with self.assertRaisesRegex(ValueError, "RECORD_REFERENCED"):
                x.e.preview_removal(x.user, a)
            self.assertEqual(x.e.record(x.user, a)["events"][-1]["event"], "EVALUATION")

    def test_abort_rolls_back_all_changes_and_preserves_other_tasks(self):
        with Lab() as x:
            a = finish(x)
            b = finish(x)
            preview = x.e.preview_removal(x.user, a)
            db = x.e._ledger.db
            db.execute("""CREATE TRIGGER force_failure BEFORE DELETE ON tasks
                        BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
            with self.assertRaises(sqlite3.Error):
                x.e.confirm_removal(x.user, a, preview["confirmation"])
            self.assertEqual(len(x.e.record(x.user, a)["events"]), preview["events"])
            self.assertTrue(x.e.record(x.user, b)["events"])
            self.assertFalse(db.execute("SELECT * FROM removal_audit").fetchall())
