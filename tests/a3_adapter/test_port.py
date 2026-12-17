import json
import runpy
import unittest
from copy import deepcopy
from pathlib import Path

from a3.adapter import create_adapter
from a3.core.engine import Engine
from tools.simulation.a3.exercise import CASES, Bench, billing, scenario, stops


class Evidence(unittest.TestCase):
    def test_pause_after_dispatch_requires_proof_and_fresh_resume(self):
        audit = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                                   "docs/assignment-3/evidence/ma/check_web.py"))["interrupted_at_pause"]
        with Bench("D") as x:
            x.start()
            x.until(lambda _: x.gate.active is not None)
            x.help()
            for attempt in range(2):
                x.adjust()
                x.command("RETURN")
                if not attempt:
                    x.wait("WAITING_ASSISTANCE", "CONFIRMED")
            x.wait("COMPLETED", "CONFIRMED")
            events = x.record()["events"]
        sent = [e["details"]["order"] for e in events if e["event"] == "ORDER_SENT"]
        done = [e["details"]["command_id"] for e in events if e["event"] == "SEGMENT_FINISHED"]
        self.assertEqual(audit(events, sent, done), sent[0]["command_id"])
        self.assertEqual([o["stage"] for o in sent if o["command_id"] in done
                          and o["operation"] == "NORMAL"], ["LEFT", "RIGHT", "FINISH"])
        stale = sent[3]["authorization_id"]
        sent[3]["authorization_id"] = sent[0]["authorization_id"]
        with self.assertRaisesRegex(ValueError, "stale retry"):
            audit(events, sent, done)
        sent[3]["authorization_id"] = stale
        proof = next(e for e in events if e["event"] == "REST_CONFIRMED")
        proof["details"]["evidence"]["last_command_id"] = None
        with self.assertRaisesRegex(ValueError, "unproven interruption"):
            audit(events, sent, done)

    def pending(self, case="A"):
        x = Bench(case)
        self.addCleanup(x.e.close)
        x.start()
        x.until(lambda _: x.gate.pending is not None)
        return x

    def test_boot_and_all_scenarios(self):
        for case, state, count in (("A","COMPLETED",3), ("B","COMPLETED",4), ("C","FAILED",0),
                                   ("D","COMPLETED",5), ("E","COMPLETED",5), ("F","TERMINATED",1)):
            r = scenario(case)
            self.assertEqual((r["final"]["state"], len(r["operations"])), (state,count))
            self.assertEqual(len(r["trials"]), 1)
            self.assertFalse(r["final"]["evaluation_eligible"])
            if case == "B":
                self.assertEqual(r["operations"].count("RECOVERY"), 1)
                self.assertEqual(r["final"]["result"]["local_recovery"], "HELD")
            if case == "F":
                self.assertEqual([a["reason"] for a in r["audit"] if a["kind"] == "REJECT"],
                                 ["DUPLICATE", "OLD_GENERATION"])
                revoked = [a["command_id"] for a in r["audit"] if a["kind"] == "REVOKE"]
                check = r["resume_check"]
                self.assertIsNone(check["pending_at_pause"])
                self.assertEqual(check["executed_at_pause"], 0)
                self.assertIsNone(check["pending_after_retries"])
                self.assertEqual(check["executed_after_retries"], 0)
                old, new = check["cancelled"], check["dispatched"]
                self.assertEqual(revoked[0], old["command_id"])
                self.assertEqual([o for o in r["orders"] if o["operation"] == "NORMAL"], [new])
                self.assertGreater(new["control_generation"], old["control_generation"])
                for key in ("command_id", "authorization_id", "decision_id", "observation_id"):
                    self.assertNotEqual(old[key], new[key])
                for event in ("HALT_ACK", "REST_SAMPLES"):
                    self.assertEqual([m["undispatched_command_id"] for m in r["feedback"]
                                      if m["event"] == event and "undispatched_command_id" in m], [old["command_id"]])

    def test_resume_with_a_different_observed_stage_stays_paused(self):
        r = scenario("F-mismatch")
        check, final = r["resume_check"], r["final"]
        self.assertEqual(check["cancelled"]["stage"], "LEFT")
        obs = check["resume_observation"]["observation"]
        self.assertEqual((obs["stage"], obs["phase"], obs["expected_hold"]), ("RIGHT", "RIGHT_SLEEVE_HOLD", True))
        self.assertEqual((final["state"], final["reason_code"], final["authority"], final["stop"]),
                         ("PAUSED", "STAGE_MISMATCH", "NONE", "CONFIRMED"))
        self.assertFalse(r["operations"])
        self.assertFalse(any(a["kind"] == "DISPATCH_SYNTHETIC" for a in r["audit"]))

    def test_replay_is_not_permission(self):
        x = self.pending("B")
        path = Path(__file__).resolve().parents[2] / "docs/assignment-3/evidence/ma/handoff-B.json"
        record = json.loads(path.read_text(encoding="utf8"))
        order = next(m["message"] for m in record["messages"] if m["kind"]=="order" and
                     m["message"]["operation"]=="RECOVERY")
        self.assertEqual(set(order), set(x.gate.pending))
        with self.assertRaises(ValueError):
            x.gate.send(order)
        self.assertFalse(x.a.executed)

    def test_target_and_identity(self):
        for k,v in (("target_xyz",[1,2,3]), ("proposal_ref","unregistered"), ("decision_id",""), ("authorization_id",""),
                    ("valid_until_wall_s",0.), ("clock_domain","elsewhere"), ("stage","END"),
                    ("duration_sim_s",12), ("observation_id","old"), ("proof_id","old"),
                    ("task_id","other"), ("profile_version","other"), ("control_generation",999)):
            with self.subTest(field=k):
                x = self.pending()
                x.gate.pending[k] = v
                x.gate.poll()
                self.assertFalse(x.a.executed)

    def test_expired_between_receive_and_poll(self):
        x = self.pending()
        x.clock.advance(.99)
        x.gate.poll()
        self.assertFalse(x.a.executed)
        self.assertEqual(x.gate.audit[-1]["kind"], "REJECT")

    def test_halt_preempts_pending(self):
        x = self.pending()
        o = deepcopy(x.gate.pending)
        h = dict(o, operation="HALT", command_id="halt", stop_request_id="h1",
                 control_generation=2, last_command_id=None, accepted_at=x.clock())
        x.gate.send(h)
        x.gate.send(o)
        x.gate.send(dict(o,command_id="late"))
        self.assertEqual(x.gate.poll()[0]["event"], "HALT_ACK")
        self.assertFalse(x.a.executed)
        self.assertIsNone(x.gate.proof)

    def test_disconnect_and_reconnect(self):
        x = self.pending()
        x.a.connected = False
        x.step()
        x.a.connected = True
        x.step()
        self.assertFalse(x.a.executed)
        self.assertEqual(x.view()["state"], "FAILED")
        self.assertEqual(x.view()["stop"], "UNCONFIRMED")
        with self.assertRaises(ConnectionError):
            x.gate.poll()
        x.step(40)
        self.assertFalse(x.view()["allowed"])
        x.e.recover_device()
        self.assertFalse(x.view()["allowed"])
        x.wait("FAILED", "CONFIRMED")
        self.assertEqual(x.view()["allowed"], ["START"])
        self.assertFalse(x.a.executed)

    def test_fault_waiting_at_sink_preempts_mailbox(self):
        x = self.pending()
        x.a._feedback.append(x.a.make_feedback(x.gate.pending, "FAULT"))
        x.step()
        self.assertFalse(x.a.executed)
        self.assertEqual(x.view()["state"], "FAILED")
        self.assertFalse(x.view()["allowed"])
        self.assertIsNone(x.gate.pending)

    def test_recheck_refuses_changed_device_and_closed_port(self):
        for change in ("device", "closed"):
            with self.subTest(change=change):
                x = self.pending()
                x.a.connected = False
                x.step()
                x.a.connected = True
                if change == "device":
                    x.a.caps["device_session"] = "replacement"
                else:
                    x.gate.close()
                x.e.recover_device()
                x.step(5)
                self.assertEqual(x.view()["stop"], "UNCONFIRMED")
                self.assertFalse(x.view()["allowed"] or x.a.executed)

    def test_cancel_recovery_does_not_refund_the_single_attempt(self):
        x = self.pending("B")
        x.command("PAUSE")
        x.wait("PAUSED", "CONFIRMED")
        self.assertEqual(x.view()["attempts"], 1)
        self.assertFalse(x.a.executed)
        x.command("RESUME")
        x.wait("WAITING_ASSISTANCE", "CONFIRMED")
        self.assertEqual(x.view()["reason_code"], "NO_RECOVERY_AVAILABLE")
        self.assertEqual(x.view()["remaining"]["attempts"], 0)
        self.assertFalse(x.a.executed or x.gate.pending)

    def test_cancel_second_motion_preserves_last_dispatch(self):
        x = self.pending()
        x.step()
        actual = x.a.executed[-1]["command_id"]
        x.until(lambda _: x.gate.pending is not None)
        pending = x.gate.pending["command_id"]
        x.command("PAUSE")
        x.wait("PAUSED", "CONFIRMED")
        self.assertEqual(len(x.a.executed), 1)
        self.assertEqual(x.feedback[-1]["last_command_id"], actual)
        self.assertEqual(x.feedback[-1]["undispatched_command_id"], pending)

    def test_recovery_attempt_is_bounded_and_bound_to_command(self):
        for attempt in (0, True, 2, 3, 4):
            with self.subTest(attempt=attempt):
                x = self.pending("B")
                x.gate.pending["attempt"] = attempt
                x.gate.poll()
                self.assertFalse(x.a.executed)
                self.assertEqual(x.gate.audit[-1]["reason"], "UNSUPPORTED_RECOVERY")

    def test_active_motion_cannot_be_attested_as_undispatched(self):
        x = self.pending()
        x.step()
        x.command("PAUSE")
        x.wait("PAUSED", "CONFIRMED")
        self.assertEqual(x.feedback[-1]["last_command_id"], x.a.executed[0]["command_id"])
        self.assertNotIn("undispatched_command_id", x.feedback[-1])
        self.assertEqual(len(x.a.executed), 1)

    def test_missing_or_conflicting_cancellation_keeps_barrier(self):
        for fault in ("missing_ack", "wrong_ack", "wrong_last", "missing_proof"):
            with self.subTest(fault=fault):
                x = self.pending()
                poll = x.a.poll

                def corrupt(timeout):
                    batch = poll(timeout)
                    for m in batch:
                        if m["event"] == "HALT_ACK" and fault == "wrong_ack":
                            m["undispatched_command_id"] = "wrong"
                        if m["event"] == "REST_SAMPLES":
                            if fault == "wrong_last":
                                m["last_command_id"] = "wrong"
                            if fault == "missing_proof":
                                del m["undispatched_command_id"]
                    return [m for m in batch if not (fault == "missing_ack" and m["event"] == "HALT_ACK")]

                x.a.poll = corrupt
                x.command("PAUSE")
                x.wait("FAILED", "UNCONFIRMED")
                self.assertFalse(x.view()["allowed"] or x.a.executed or x.gate.proof)
                self.assertIsNotNone(x.gate.halt)

    def test_timeout_heartbeats_do_not_reissue_stop_or_unlock(self):
        with Bench("C") as x:
            x.start()
            x.wait("FAILED", "UNCONFIRMED")
            before = len(x.a.sent)
            x.step(50)
            self.assertEqual(len(x.a.sent), before)
            self.assertFalse(x.view()["allowed"] or x.e._rt.lost or x.a.executed)
            x.a.auto_rest = True
            x.step(3)
            self.assertFalse(x.view()["allowed"])
            x.e.recover_device()
            x.wait("FAILED", "CONFIRMED")
            self.assertEqual(x.view()["allowed"], ["START"])

    def test_pause_before_dispatch_and_resume(self):
        with Bench() as x:
            x.start()
            x.until(lambda _: x.e._rt.accepted is not None)
            before = x.view()["remaining"]
            x.command("PAUSE")
            x.wait("PAUSED","CONFIRMED")
            self.assertFalse(x.a.executed)
            x.command("RESUME")
            x.wait("RUNNING")
            self.assertLessEqual(x.view()["remaining"]["active_sim_s"], before["active_sim_s"])
            x.wait("COMPLETED", "CONFIRMED")

    def test_input_invalidated_after_observation(self):
        x = self.pending()
        x.gate.observed["inside_workspace"] = False
        x.gate.poll()
        self.assertFalse(x.a.executed)

    def test_dispatch_order_and_read_only_status(self):
        r = scenario("A")
        events = r["feedback"]
        for order in r["orders"]:
            if order["operation"] == "NORMAL":
                obs = next(e["observation"] for e in events if e["event"] == "OBSERVATION"
                           and e["observation"]["observation_id"] == order["observation_id"])
                log = [a for a in r["audit"] if a["command_id"] == order["command_id"]]
                self.assertEqual([a["kind"] for a in log], ["RECEIVE","DISPATCH_SYNTHETIC","FINISH"])
                self.assertLessEqual(obs["capture_wall_monotonic_s"], log[0]["wall_s"])
                self.assertLessEqual(log[1]["wall_s"], order["valid_until_wall_s"])
        self.assertEqual(r["final"]["result"]["quality"],"NOT_ASSESSED")

    def test_terminate_recovery(self):
        with Bench("B") as x:
            x.a.auto_finish = False
            x.start()
            x.until(lambda _: bool(x.a.executed))
            x.command("TERMINATE")
            x.wait("TERMINATED", "CONFIRMED")
            self.assertEqual([o["operation"] for o in x.a.executed], ["RECOVERY"])

    def test_timeout_and_rest(self):
        self.assertEqual([r["issue"] for r in stops().values()], [None,"REST_MOTION",
                         "REST_QUEUE_OR_BARRIER","REST_TIME","ACK_ONLY","REST_QUEUE_OR_BARRIER","REST_CHANNELS"])
        x = self.pending()
        x.clock.advance(1.01)
        with self.assertRaises(ConnectionError):
            x.gate.poll()
        self.assertFalse(x.a.executed)

    def test_physics_lock(self):
        port = create_adapter(dict(mode="isolated_simulation"))
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_EVIDENCE"):
            Engine(port,source="simulation")
        for op in ("ADJUST","NORMAL","RECOVERY"):
            with self.assertRaises(ValueError):
                port.send(dict(operation=op))
        self.assertFalse(port.poll())

    def test_billing(self):
        b = billing()
        self.assertTrue(b["first"])
        self.assertFalse(b["duplicate"] or b["over_cap_reservation"])
        self.assertEqual(b["missing_price"], "REJECTED")
        self.assertAlmostEqual(b["terminal_usd"], .275)
        self.assertGreater(b["terminal_usd"], b["cap"])
        self.assertIsNone(b["actual_invoice"])

    def test_frozen_repeat(self):
        for c in CASES:
            a,b = scenario(c),scenario(c)
            self.assertEqual(a["operations"],b["operations"])
            self.assertEqual(a["final"]["result"],b["final"]["result"])
            self.assertNotEqual(a["trials"], b["trials"])
