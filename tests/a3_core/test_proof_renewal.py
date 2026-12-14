"""Proof expiry must trigger a new measurement, never a timestamp extension."""
import unittest

from a3.core.demo import Lab
from a3.core.fixtures import intent


def pending_renewal(lab):
    lab.step(12)
    lab.start()
    lab.until(lambda _: lab.e._rt.accepted is not None)
    original = lab.e._rt.accepted
    lab.step()
    return original


class RenewalTests(unittest.TestCase):
    def test_32_start_offsets_cover_stale_validation_and_stale_dispatch(self):
        for delay in range(32):
            with self.subTest(delay=delay), Lab() as x:
                x.step(delay)
                request = x.command("START", profile_version="shirt-1", prepared=True)
                x.step(75)
                self.assertEqual(x.view()["state"], "COMPLETED")
                self.assertEqual(x.view()["stop"], "CONFIRMED")
                self.assertFalse(x.view()["result"]["help_requested"])
                self.assertEqual(x.submit(request)["original"]["disposition"], "ACCEPTED")
                self.assertEqual([o["stage"] for o in x.a.executed], ["LEFT", "RIGHT", "FINISH"])
                self.assertEqual(x.view()["attempts"], 0)

    def test_realtime_remeasures_before_publishing_run_permissions(self):
        for delay in (0, 11, 12, 17, 18, 30):
            with self.subTest(delay=delay), Lab() as x:
                x.e._rt.measure_at_entry = True
                for action in ("START", "RESUME"):
                    x.step(delay)
                    previous = x.e._rt.proof
                    x.command(action, **({"profile_version": "shirt-1", "prepared": True}
                                         if action == "START" else {}))
                    self.assertEqual(x.view()["state"], "VALIDATING")
                    self.assertEqual(x.view()["authority"], "NONE")
                    view = x.wait("RUNNING")
                    self.assertNotEqual(x.e._rt.proof, previous)
                    pause = intent(view, "PAUSE")
                    x.step(6)
                    self.assertEqual(x.submit(pause)["disposition"], "QUEUED")
                    x.wait("PAUSED", "CONFIRMED")
                    self.assertEqual(x.submit(pause)["original"]["disposition"], "ACCEPTED")
                    self.assertEqual(x.submit(intent(view, "PAUSE"))["reason_code"], "OLD_GENERATION")

    def test_realtime_adjust_waits_for_its_own_measurement_and_can_be_cancelled(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel), Lab() as x:
                x.e._rt.measure_at_entry = True
                x.start()
                x.help()
                x.command("TAKE_CONTROL")
                x.wait("ASSISTING")
                x.step(12)
                old = x.e._rt.proof
                request = x.command("ADJUST", adjustment_id="realign")
                self.assertEqual(x.view()["authority"], "NONE")
                self.assertFalse(x.view()["adjustments"])
                if cancel:
                    x.command("TERMINATE")
                    x.wait("TERMINATED", "CONFIRMED")
                    self.assertEqual(x.submit(request)["original"]["disposition"], "REJECTED")
                    self.assertFalse(x.a.executed)
                else:
                    x.until(lambda v: "RETURN" in v["allowed"])
                    self.assertEqual(len(x.a.executed), 1)
                    self.assertNotEqual(old, x.a.executed[0]["proof_id"])
                    self.assertEqual(x.submit(request)["original"]["disposition"], "ACCEPTED")

    def test_retake_never_reuses_the_authorization_frame_or_stop_id(self):
        with Lab() as x:
            old = pending_renewal(x)
            self.assertFalse(x.a.executed)
            self.assertEqual(x.view()["state"], "RUNNING")
            self.assertEqual(x.view()["authority"], "NONE")
            x.wait("COMPLETED", "CONFIRMED")
            new = x.a.executed[0]
            for key in ("proof_id", "observation_id", "decision_id", "authorization_id", "command_id"):
                self.assertNotEqual(old[key], new[key], key)
            self.assertGreater(new["control_generation"], old["control_generation"])
            events = x.record()["events"]
            renewed = next(e for e in events if e["event"] == "HALT_REQUESTED")
            self.assertEqual(renewed["details"]["revoked_command"], old["command_id"])
            self.assertEqual(renewed["details"]["reason"], "RENEW_NORMAL_PROOF")
            self.assertEqual(len(x.a.executed), 3)

    def test_pause_terminate_disconnect_and_timeout_interrupt_renewal(self):
        for reason in ("PAUSE", "TERMINATE", "UI_LOST", "TIMEOUT"):
            with self.subTest(reason=reason), Lab() as x:
                pending_renewal(x)
                if reason == "UI_LOST":
                    x.e.disconnect(x.user)
                    x.user = dict(x.user, session_id="relogin")
                elif reason == "TIMEOUT":
                    x.a.auto_rest = False
                else:
                    self.assertEqual(x.submit(intent(x.view(), reason))["disposition"], "QUEUED")
                x.step(38)
                expected = {"TERMINATE": "TERMINATED", "TIMEOUT": "FAILED"}.get(reason, "PAUSED")
                self.assertEqual(x.view()["state"], expected)
                self.assertEqual(x.view()["authority"], "NONE")
                self.assertFalse(x.a.executed)

    def test_a_second_expiry_stops_the_retry_cycle(self):
        with Lab() as x:
            pending_renewal(x)
            x.until(lambda _: x.e._rt.accepted is not None)
            x.step(dt=.79)
            x.wait("WAITING_ASSISTANCE", "CONFIRMED")
            self.assertEqual(x.view()["reason_code"], "REST_EXPIRED")
            self.assertFalse(x.a.executed)
            x.step(45)
            self.assertEqual(x.view()["state"], "WAITING_ASSISTANCE")

    def test_unverified_rejection_of_an_actual_motion_cannot_repeat_it(self):
        with Lab() as x:
            x.a.auto_finish = False
            x.start()
            x.until(lambda _: bool(x.a.executed))
            cmd = x.a.executed[0]
            x.a._feedback.append(x.a.make_feedback(cmd, "REJECTED", reason_code="REST_EXPIRED"))
            x.step(42)
            self.assertEqual(len(x.a.executed), 1)
            self.assertFalse(x.view()["allowed"])
            self.assertEqual(x.view()["stop"], "UNCONFIRMED")
