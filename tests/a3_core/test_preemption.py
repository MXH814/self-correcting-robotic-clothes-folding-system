"""A transport can receive a command now but dispatch it on its next poll."""
import unittest

from a3.core.demo import Lab
from a3.core.fixtures import intent
from a3.core.guards import rest_error
from a3.run import SYNTHETIC_ADAPTER_PROFILE


class Mailbox:
    """One-slot transport in front of the independent final software sink."""

    def __init__(self, lab):
        self.sink = lab.a
        self.pending = None
        self.cancelled = []
        lab.e._rt.adapter = self

    def capabilities(self):
        return self.sink.capabilities()

    def send(self, order):
        if order["operation"] in ("NORMAL", "RECOVERY", "ADJUST"):
            if self.pending:
                raise RuntimeError("MAILBOX_FULL")
            self.pending = order
        else:
            if order["operation"] == "HALT" and self.pending:
                self.cancelled.append(self.pending)
                self.pending = None
            self.sink.send(order)

    def poll(self, timeout_ms):
        if self.pending:
            motion, self.pending = self.pending, None
            self.sink.send(motion)
        return self.sink.poll(timeout_ms)


def stage(lab, *, after=0, manual=False):
    box = Mailbox(lab)
    lab.start()
    if manual:
        lab.help()
        lab.command("TAKE_CONTROL")
        lab.command("ADJUST", adjustment_id="realign")
    lab.until(lambda _: box.pending is not None and len(lab.a.executed) == after)
    return box


class PreemptionTests(unittest.TestCase):
    def test_one_attempt_web_profile_never_queues_an_unsupported_second_recovery(self):
        with Lab("B", profile=SYNTHETIC_ADAPTER_PROFILE) as x:
            box = stage(x)
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            self.assertEqual(x.view()["remaining"]["attempts"], 0)
            x.command("RESUME")
            x.wait("WAITING_ASSISTANCE", "CONFIRMED")
            self.assertEqual(x.view()["reason_code"], "NO_RECOVERY_AVAILABLE")
            self.assertEqual(x.view()["attempts"], 1)
            self.assertEqual(len(box.cancelled), 1)
            self.assertIsNone(box.pending)
            self.assertFalse(x.a.executed)

    def test_pause_and_terminate_beat_poll_dispatch_without_refunding_recovery(self):
        for case in ("A", "B"):
            for action in ("PAUSE", "TERMINATE"):
                with self.subTest(case=case, action=action), Lab(case) as x:
                    box = stage(x)
                    motion = box.pending
                    request = x.command(action)
                    self.assertFalse(x.a.executed)
                    self.assertEqual(box.cancelled, [motion])
                    state = "PAUSED" if action == "PAUSE" else "TERMINATED"
                    x.wait(state, "CONFIRMED")
                    stops = [e for e in x.record()["events"] if e["event"] == "HALT_REQUESTED"]
                    self.assertEqual(stops[-1]["details"]["trigger_request_id"], request["request_id"])
                    self.assertEqual(x.view()["attempts"], int(case == "B"))
                    self.assertEqual(x.submit(request)["original"]["disposition"], "ACCEPTED")
                    self.assertFalse(x.a.executed)
                    self.assertNotEqual(x.view()["result"]["local_recovery"], "CHECK_PENDING")
                    if action == "PAUSE":
                        x.command("RESUME")
                        x.wait("COMPLETED", "CONFIRMED")
                        self.assertEqual(x.view()["attempts"], 2 * int(case == "B"))
                        self.assertNotIn(motion["command_id"], [o["command_id"] for o in x.a.executed])

    def test_disconnect_before_first_and_later_motion_uses_last_actual_dispatch(self):
        for case in ("A", "B"):
            for count in (0, 1):
                with self.subTest(case=case, count=count), Lab(case) as x:
                    box = stage(x, after=count)
                    last = x.a.executed[-1]["command_id"] if count else None
                    revoked = box.pending["command_id"]
                    x.e.disconnect(x.user)
                    x.user = dict(x.user, session_id="relogin")
                    x.step(5)
                    self.assertEqual(x.view()["stop"], "CONFIRMED")
                    self.assertEqual(x.view()["state"], "PAUSED")
                    self.assertEqual(x.view()["allowed"], [])
                    self.assertEqual(len(x.a.executed), count)
                    event = [e for e in x.record()["events"] if e["event"] == "REST_CONFIRMED"][-1]
                    proof = event["details"]["evidence"]
                    self.assertEqual(proof["last_command_id"], last)
                    self.assertEqual(proof["undispatched_command_id"], revoked)
                    x.e.bind(x.user, x.view()["task_id"])
                    x.command("TERMINATE")
                    x.wait("TERMINATED", "CONFIRMED")
                    self.assertEqual(x.a.sent[-1]["last_command_id"], last)

    def test_reject_missing_wrong_and_conflicting_cancellation_evidence(self):
        for fault in ("missing", "unknown", "wrong_last", "no_ack", "wrong_ack", "wrong_stop",
                      "moving", "invalid_ack", "active", "queued"):
            with self.subTest(fault=fault), Lab() as x:
                box = stage(x, after=1)
                poll = box.poll

                def tamper(timeout_ms, poll=poll, fault=fault):
                    messages = poll(timeout_ms)
                    for m in messages:
                        if m["event"] == "HALT_ACK" and fault == "wrong_ack":
                            m["undispatched_command_id"] = "wrong"
                        if m["event"] == "HALT_ACK" and fault == "invalid_ack":
                            m["undispatched_command_id"] = float("nan")
                        if m["event"] == "REST_SAMPLES":
                            if fault == "missing":
                                m.pop("undispatched_command_id", None)
                            elif fault == "unknown":
                                m["undispatched_command_id"] = "wrong"
                            elif fault == "wrong_last":
                                m["last_command_id"] = None
                            elif fault == "wrong_stop":
                                m["stop_request_id"] = "other"
                            elif fault == "moving":
                                m["samples"][-1]["velocities"]["joint"] = .02
                            elif fault == "active":
                                m["segment_active"] = True
                            elif fault == "queued":
                                m["queue_empty"] = False
                    return [m for m in messages if not (fault == "no_ack" and m["event"] == "HALT_ACK")]

                box.poll = tamper
                x.e.disconnect(x.user)
                x.user = dict(x.user, session_id="new")
                x.step(27)
                self.assertEqual(x.view()["stop"], "UNCONFIRMED")
                self.assertEqual(x.view()["state"], "FAILED")
                self.assertFalse(x.view()["allowed"])
                self.assertEqual(len(x.a.executed), 1)
                box.poll = poll
                x.e.recover_device()
                x.wait("FAILED", "CONFIRMED")
                self.assertEqual(len(x.a.executed), 1)

    def test_legacy_device_cannot_substitute_an_earlier_id(self):
        with Lab("A") as x:
            box = stage(x)
            x.e._rt.caps.pop("can_attest_undispatched")
            x.a.caps.pop("can_attest_undispatched")
            x.command("PAUSE")
            self.assertNotIn("previous_command_id", x.a.sent[-1])
            self.assertTrue(box.cancelled)
            x.wait("FAILED", "UNCONFIRMED")
            self.assertEqual(x.view()["reason_code"], "REST_TIMEOUT")
            self.assertFalse(x.a.executed)

    def test_simulator_cannot_reuse_a_software_non_dispatch_attestation(self):
        with Lab() as x:
            stage(x)
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            proof = x.record()["events"][-1]["details"]["evidence"]
            halt = x.a.sent[-1]
            self.assertIsNone(rest_error(proof, halt, x.a.caps, x.clock()))
            for caps in (dict(x.a.caps, source="simulation"),
                         dict(x.a.caps, can_attest_undispatched=False)):
                self.assertEqual(rest_error(proof, halt, caps, x.clock()), "REST_IDENTITY")

    def test_termination_of_pending_manual_command_and_user_loss(self):
        for control in ("TERMINATE", "DISCONNECT"):
            with self.subTest(control=control), Lab() as x:
                box = stage(x, manual=True)
                self.assertEqual(box.pending["operation"], "ADJUST")
                if control == "TERMINATE":
                    x.command(control)
                    state = "TERMINATED"
                else:
                    x.e.disconnect(x.user)
                    x.user = dict(x.user, session_id="new")
                    state = "WAITING_ASSISTANCE"
                x.step(5)
                self.assertEqual((x.view()["state"], x.view()["stop"]), (state, "CONFIRMED"))
                self.assertFalse(x.a.executed)
                self.assertEqual(x.view()["authority"], "NONE")

    def test_fault_still_beats_queued_termination(self):
        with Lab() as x:
            box = stage(x)
            x.a._feedback.append(x.a.make_feedback(box.pending, "FAULT"))
            request = x.command("TERMINATE")
            self.assertEqual(x.view()["state"], "FAILED")
            self.assertEqual(x.view()["stop"], "UNCONFIRMED")
            self.assertEqual(x.submit(request)["original"]["reason_code"], "ADAPTER_DISCONNECTED")
            self.assertFalse(x.a.executed)

    def test_terminate_wins_over_pause_and_causes_one_stop(self):
        with Lab() as x:
            stage(x)
            before = len(x.a.sent)
            pause = intent(x.view(), "PAUSE")
            stop = intent(x.view(), "TERMINATE")
            x.submit(pause)
            x.submit(stop)
            x.wait("TERMINATED", "CONFIRMED")
            self.assertEqual(x.submit(pause)["original"]["disposition"], "REJECTED")
            self.assertEqual(x.submit(stop)["original"]["disposition"], "ACCEPTED")
            self.assertEqual([o["operation"] for o in x.a.sent[before:]], ["HALT"])
            self.assertFalse(x.a.executed)

    def test_already_dispatched_motion_must_not_be_reported_as_cancelled(self):
        with Lab() as x:
            x.a.auto_finish = False
            stage(x)
            x.step()
            actual = x.a.executed[-1]["command_id"]
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            event = [e for e in x.record()["events"] if e["event"] == "REST_CONFIRMED"][-1]
            proof = event["details"]["evidence"]
            self.assertEqual(proof["last_command_id"], actual)
            self.assertNotIn("undispatched_command_id", proof)
