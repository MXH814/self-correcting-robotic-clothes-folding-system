import json
import unittest
from copy import deepcopy
from pathlib import Path

from a3.adapter import create_adapter
from a3.core.engine import Engine
from tools.simulation.a3.exercise import Bench, billing, scenario, stops


class Evidence(unittest.TestCase):
    def pending(self, case="A"):
        x = Bench(case)
        self.addCleanup(x.e.close)
        x.start()
        x.until(lambda _: x.gate.pending is not None)
        return x

    def test_boot_and_all_scenarios(self):
        for case, state, count in (("A","COMPLETED",3), ("B","COMPLETED",4), ("C","FAILED",0),
                                   ("D","COMPLETED",5), ("F","TERMINATED",1)):
            r = scenario(case)
            self.assertEqual((r["final"]["state"], len(r["operations"])), (state,count))
            self.assertEqual(len(r["trials"]), 1)
            self.assertFalse(r["final"]["evaluation_eligible"])
            if case == "B":
                self.assertEqual(r["operations"].count("RECOVERY"), 1)
                self.assertEqual(r["final"]["result"]["local_recovery"], "HELD")
            if case == "F":
                self.assertIn("OLD_GENERATION", [a.get("reason") for a in r["audit"]])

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
        for c in "ABCDF":
            a,b = scenario(c),scenario(c)
            self.assertEqual(a["operations"],b["operations"])
            self.assertEqual(a["final"]["result"],b["final"]["result"])
            self.assertNotEqual(a["trials"], b["trials"])
