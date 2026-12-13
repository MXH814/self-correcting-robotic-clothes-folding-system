"""Races at the actual writer and worker boundaries. Only a software double can receive orders."""
import threading
import unittest
from dataclasses import replace

from a3.core.demo import Lab
from a3.core.detectors import fixture_detector
from a3.core.fixtures import intent
from a3.core.worker import score


class DeadlineTests(unittest.TestCase):
    def test_failure_between_accept_and_send_blocks_dispatch(self):
        with Lab("B") as x:
            x.start()
            x.until(lambda v: v["attempts"] == 1)
            accepted = x.record()["events"][-1]
            self.assertEqual(accepted["event"], "ORDER_ACCEPTED")
            x.e._ledger.db.execute("PRAGMA query_only=ON")
            x.step()
            self.assertEqual(len(x.a.executed), 0, "new dispatch after loss of writable storage")
            self.assertEqual(x.a.sent[-1]["operation"], "HALT")
            self.assertEqual(x.view()["integrity"], "WRITE_FAILED")
            self.assertEqual(x.view()["attempts"], 1)

    def test_old_frame_is_not_submitted_and_three_unusable_stop(self):
        with Lab() as x:
            x.start()
            x.a.age_s = 1.001
            v = x.wait("WAITING_ASSISTANCE", "CONFIRMED")
            events = x.record()["events"]
            self.assertEqual(v["reason_code"], "THREE_UNUSABLE")
            self.assertEqual([e["details"]["count"] for e in events if e["event"] == "UNUSABLE"],
                             [1, 2, 3])
            self.assertFalse(any(e["event"] == "DECISION_STARTED" for e in events))
            self.assertFalse(x.a.executed)

    def test_worker_rechecks_age_at_entry_and_ignores_invalid_scores(self):
        with Lab() as x:
            called = []
            d = replace(fixture_detector(), score=lambda phase, data: called.append(phase))
            self.assertEqual(score(d, "LEFT_SLEEVE_HOLD", (.1,), x.clock()-1.001,
                                   x.clock).error, "STALE_AT_INFERENCE")
            self.assertFalse(called)
            result = score(d, "LEFT_SLEEVE_HOLD", (.1,), x.clock()-1., x.clock)
            self.assertIsNone(result.error)
            self.assertEqual(len(called), 1)
        for value in (None, float("nan"), -1., True):
            with self.subTest(value=value), Lab(detector=replace(
                    fixture_detector(), score=lambda phase, data, v=value: v)) as x:
                x.start()
                self.assertEqual(x.wait("WAITING_ASSISTANCE")["reason_code"], "INVALID_SCORE_OR_CLOCK")
                self.assertFalse(x.a.executed)

    def test_slow_policy_never_holds_stop_path_and_late_result_is_audited(self):
        started, unblock, finished = threading.Event(), threading.Event(), threading.Event()

        def block(phase, features):
            started.set()
            unblock.wait(4)
            finished.set()
            return 1.

        with Lab(detector=replace(fixture_detector(), score=block), inline=False) as x:
            try:
                x.start()
                x.step()
                self.assertTrue(started.wait(1))
                decision = x.e._rt.pending
                x.command("PAUSE")
                x.wait("PAUSED", "CONFIRMED")
                self.assertFalse(finished.is_set())
                self.assertFalse(x.a.executed)
            finally:
                unblock.set()
            decision["future"].result(timeout=1)
            x.step()
            self.assertEqual(x.view()["state"], "PAUSED")
            self.assertEqual(x.view()["unusable"], 0)
            self.assertTrue(any(e["event"] == "LATE_SCORE_DISCARDED"
                                for e in x.record()["events"]))

    def test_expired_results_while_physics_is_frozen(self):
        started, release = threading.Event(), threading.Event()

        def block(phase, features):
            started.set()
            release.wait(5)
            return 1.

        with Lab(inline=False, detector=replace(fixture_detector(), score=block)) as x:
            try:
                x.start()
                x.step()
                self.assertTrue(started.wait(1))
                sim = x.a._sim
                x.step(25)  # 1.25 s, no new physics frames
                self.assertEqual(sim, x.a._sim)
                release.set()
                x.e._rt.pending["future"].result(timeout=1)
                x.step()
                issue = [e for e in x.record()["events"] if e["event"] == "UNUSABLE"]
                self.assertEqual(issue[0]["details"]["reason"], "STALE_RESULT")
                self.assertFalse(x.a.executed)
            finally:
                release.set()

    def test_timeout_cancels_three_different_decisions_once_each(self):
        release = threading.Event()

        def block(phase, features):
            release.wait(8)
            return .1

        with Lab(inline=False, detector=replace(fixture_detector(), score=block)) as x:
            try:
                x.start()
                x.until(lambda v: v["state"] == "WAITING_ASSISTANCE", limit=150)
                events = x.record()["events"]
                timeouts = [e["details"] for e in events if e["event"] == "DECISION_TIMEOUT"]
                self.assertEqual(len(set(e["decision_id"] for e in timeouts)), 3)
                self.assertTrue(all(2. <= e["elapsed_s"] < 2.001 for e in timeouts))
                self.assertFalse(x.a.executed)
            finally:
                release.set()

    def test_recheck_after_spending_time_in_journal(self):
        with Lab() as x:
            x.start()
            x.until(lambda v: x.e._rt.accepted is not None)
            # Make one fresh frame old without dropping the adapter heartbeat.
            old = x.e._rt.accepted["command_id"]
            x.a._feedback.append(x.a.make_feedback(x.a.sent[-1], "HEARTBEAT"))
            x.clock.advance(.55)
            x.e._rt.feedback(x.a.poll(0)[-1])
            x.step(dt=.5)
            self.assertFalse(x.a.executed)
            reasons = [e["details"]["reason"] for e in x.record()["events"]
                       if e["event"] == "UNUSABLE"]
            self.assertIn("STALE_AT_DISPATCH", reasons)
            self.assertFalse(any(o["command_id"] == old for o in x.a.sent))

    def test_duplicate_feedback_and_late_command_do_not_move_stage(self):
        with Lab() as x:
            x.a.auto_finish = False
            x.start()
            x.until(lambda v: len(x.a.executed) == 1)
            old = x.a.executed[0]
            msg = x.a.make_feedback(old, "SEGMENT_FINISHED", queue_empty=True, segment_active=False,
                                    stage_complete=True, stage="LEFT", evidence_ref="done")
            x.a._feedback.extend([msg, msg])
            x.submit(intent(x.view(), "PAUSE"))
            x.step()
            self.assertEqual(x.e._rt.t.stages, [])
            self.assertEqual(x.view()["state"], "PAUSED")
            self.assertEqual(len(x.a.executed), 1)
