"""Device reachability, authority and stop evidence are separate concerns."""
import unittest

from a3.core.demo import Lab
from a3.core.fixtures import intent


def halts(lab):
    return [o for o in lab.a.sent if o["operation"] == "HALT"]


class LinkTests(unittest.TestCase):
    def test_timeout_with_live_heartbeats_stays_locked_without_repeated_stops(self):
        with Lab("C") as x:
            x.start()
            x.wait("FAILED", "UNCONFIRMED")
            before = x.view()
            last = halts(x)[-1]
            self.assertGreater(before["control_generation"], last["control_generation"])
            x.step(100)
            self.assertEqual(x.view()["sequence_no"], before["sequence_no"])
            self.assertEqual(x.view()["control_generation"], before["control_generation"])
            self.assertFalse(x.e._rt.lost)
            self.assertEqual(len(halts(x)), 2)  # boot and the failed stop
            self.assertEqual(x.view()["reason_code"], "REST_TIMEOUT")
            self.assertEqual(x.view()["allowed"], [])
            self.assertFalse(x.a.executed)
            x.a.auto_rest = True  # delayed proof from the timed-out request
            x.step(4)
            self.assertEqual(x.view()["stop"], "UNCONFIRMED")
            self.assertFalse(x.view()["allowed"])
            x.e.recover_device()
            x.wait("FAILED", "CONFIRMED")
            self.assertEqual(x.view()["allowed"], ["START"])
            self.assertEqual(len(halts(x)), 3)

    def test_stale_or_foreign_heartbeat_does_not_hide_real_loss_after_timeout(self):
        for fault in ("replayed", "session", "generation", "unsent", "task", "invalid_seq"):
            with self.subTest(fault=fault), Lab("C") as x:
                x.start()
                x.wait("FAILED", "UNCONFIRMED")
                old = halts(x)[-1]
                seq = x.a._seq

                def corrupt(timeout_ms, old=old, seq=seq, fault=fault):
                    m = x.a.make_feedback(old, "HEARTBEAT")
                    m.update({"replayed": {"sequence_no": seq},
                              "session": {"device_session": "other"},
                              "generation": {"control_generation": old["control_generation"] - 1},
                              "unsent": {"control_generation": x.e._rt.generation},
                              "task": {"task_id": "foreign"},
                              "invalid_seq": {"sequence_no": True}}[fault])
                    return [m]

                x.a.poll = corrupt
                x.step(28)
                self.assertTrue(x.e._rt.lost)
                self.assertEqual(len(halts(x)), 3)
                self.assertEqual(x.view()["state"], "FAILED")
                self.assertEqual(x.view()["stop"], "UNCONFIRMED")
                self.assertFalse(x.view()["allowed"])

    def test_actual_loss_after_timeout_is_detected_once(self):
        with Lab("C") as x:
            x.start()
            x.wait("FAILED", "UNCONFIRMED")
            x.step(40)
            self.assertFalse(x.e._rt.lost)
            x.a.connected = False
            x.step(60)
            self.assertTrue(x.e._rt.lost)
            reasons = [e["details"]["reason"] for e in x.record()["events"]
                       if e["event"] == "HALT_REQUESTED"]
            self.assertEqual(reasons, ["MODEL_OR_CALIBRATION_UNAVAILABLE", "ADAPTER_DISCONNECTED"])
            self.assertEqual(x.view()["result"]["terminal_reason"], "REST_TIMEOUT")

    def test_rejected_next_start_does_not_disconnect_idle_device(self):
        with Lab() as x:
            x.start()
            x.wait("COMPLETED", "CONFIRMED")
            x.command("START", prepared=False, profile_version="shirt-1")
            x.step(55)
            self.assertEqual(x.view()["state"], "READY")
            self.assertEqual(x.view()["allowed"], ["START"])
            x.start()
            x.wait("COMPLETED", "CONFIRMED")

    def test_poll_failure_is_latched_and_queued_requests_settled_once(self):
        for fault in ("exception", "bad_batch", "explicit"):
            with self.subTest(fault=fault), Lab() as x:
                x.start()
                before = len(halts(x))
                poll = x.a.poll
                polls = []

                def fail(timeout_ms, polls=polls, fault=fault):
                    polls.append(timeout_ms)
                    if fault == "exception":
                        raise ConnectionError("fixture")
                    if fault == "explicit":
                        return [x.a.make_feedback(x.a.sent[-1], "FAULT")]
                    return None

                x.a.poll = fail
                stop = intent(x.view(), "TERMINATE")
                self.assertEqual(x.submit(stop)["disposition"], "QUEUED")
                x.step()
                locked = x.view()
                self.assertEqual(locked["state"], "FAILED")
                self.assertEqual(locked["stop"], "UNCONFIRMED")
                self.assertEqual(x.submit(stop)["original"]["disposition"], "REJECTED")
                x.step(100)
                self.assertEqual(x.view()["sequence_no"], locked["sequence_no"])
                self.assertEqual(x.view()["control_generation"], locked["control_generation"])
                self.assertEqual(len(halts(x)), before + 1)
                self.assertEqual(len(polls), 1)
                self.assertFalse(x.e._intents)
                x.a.poll = poll
                x.step(10)
                self.assertFalse(x.view()["allowed"])
                x.e.recover_device()
                x.wait("FAILED", "CONFIRMED")
                self.assertEqual(x.view()["allowed"], ["START"])
                self.assertFalse(x.a.executed)

    def test_device_loss_before_any_start_cannot_replay_a_queued_start(self):
        with Lab() as x:
            req = intent(x.view(), "START", prepared=True, profile_version="shirt-1")
            x.submit(req)
            poll = x.a.poll
            x.a.poll = lambda timeout: None
            x.step()
            self.assertEqual(x.submit(req)["original"]["reason_code"], "ADAPTER_DISCONNECTED")
            x.a.poll = poll
            x.e.recover_device()
            x.step(30)
            self.assertEqual(x.view()["state"], "READY")
            self.assertIsNone(x.view()["task_id"])
            self.assertFalse(x.a.executed)
