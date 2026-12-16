"""Transport faults use no Kit and are never included in the simulator evidence."""
import io
import unittest
from copy import deepcopy
from time import perf_counter

from a3.adapter.ipc import DOMAIN, Inbox, ProbeGate, bounds, proof_time, send
from a3.adapter.rest import StopPort
from a3.core.assembly import capability_id
from a3.core.guards import capabilities_error, Profile
from tools.simulation.a3.paired import choose
from tools.simulation.a3.verify_ipc import check_action


class CrossProcess(unittest.TestCase):
    def setUp(self):
        self.brakes = []
        self.port = p = StopPort([[str(i) for i in range(30)] for _ in range(2)],
                                 perf_counter, lambda:0., self.brakes.append)
        p.caps["clock_domain"] = DOMAIN
        self.gate = ProbeGate(p,[("left","close"),("left","open")])
        p.generation, p.confirmed = 1, "boot"
        stamp = perf_counter()
        p.window = [dict(wall_s=stamp)]
        self.msg = dict(source="simulation", schema_version="folding-a3/1", profile_version="shirt-1",
                        device_session=p.caps["device_session"], clock_domain=DOMAIN,
                        task_id="task", trial_id="trial", authorization_id="grant", command_id="one",
                        control_generation=1, proof_id="boot", sample_s=stamp, operation="STEP",
                        side="left", pose="close")
        self.next = dict(self.msg,command_id="cancel-one",operation="DEFERRED_STEP")
        self.continue_step = dict(operation="CONTINUE_STEP",command_id="cancel-one",
                                  authorization_id="grant",control_generation=1)

    def stage(self):
        self.gate.step(self.msg,lambda a:True,self.next)
        self.assertEqual(list(self.port.queue),["cancel-one"])

    def test_reachable_second_step(self):
        self.stage()
        self.gate.advance(self.continue_step,lambda a:True)
        self.assertEqual(self.port.dispatches,["one","cancel-one"])
        with self.assertRaises(ValueError):
            self.gate.advance(self.continue_step,lambda a:True)

    def test_halt_preempts_second_step(self):
        self.stage()
        halt = dict(self.msg,operation="HALT",stop_request_id="stop",command_id="halt",
                    accepted_at=perf_counter(),last_command_id="one",control_generation=2)
        self.gate.halt(halt)
        self.assertEqual(self.port.cancelled, ["cancel-one"])
        self.assertIsNone(self.gate.pending)
        self.assertTrue(self.port.locked)
        self.assertFalse(self.port.queue)
        with self.assertRaises(ValueError):
            self.gate.advance(self.continue_step,lambda a:True)
        for msg,reason in [(self.msg,"DUPLICATE"),(dict(self.msg,command_id="old"),"OLD_GENERATION")]:
            self.assertEqual(self.gate.step(msg,lambda a:True),dict(count=1,reject=reason))
        self.assertEqual(self.port.dispatches,["one"])
        self.assertIsNone(self.port.confirmed)

    def test_disconnect_revokes(self):
        self.stage()
        self.gate.disconnect()
        self.assertEqual(self.brakes, [dict(stop_request_id="local-disconnect")])
        self.assertFalse(self.port.queue or self.port.confirmed or self.gate.pending)
        with self.assertRaises(ValueError):
            self.gate.advance(self.continue_step,lambda a:True)

    def test_reject_foreign_poses_and_stale_proof(self):
        for field,value in (("side","right"),("pose","open"),("task_id",""),("device_session","foreign"),
                            ("control_generation",True),("sample_s",0),("proof_id","other"),
                            ("clock_domain","sim"),("source","synthetic"),("schema_version","wrong")):
            with self.subTest(field=field):
                self.assertIn("reject",self.gate.step(dict(self.msg,**{field:value}),lambda a:True))
        self.assertFalse(self.port.dispatches)

    def test_no_implicit_ui_approval(self):
        caps = self.port.capabilities()
        self.assertEqual(capabilities_error(caps, Profile(), "simulation"), "INVALID_CAPABILITIES")
        other = deepcopy(caps)
        other["channels"].popitem()
        self.assertNotEqual(capability_id(caps),capability_id(other))

    def test_offline_step_must_match_frozen_device_and_previous_window(self):
        stamp = self.port.window[-1]["wall_s"]
        action = dict(self.msg, received=stamp+.01, dispatch=stamp+.02)
        caps = self.port.capabilities()
        check_action(action, caps, stamp, set())
        for field, value in (("device_session", "foreign"), ("source", "synthetic"),
                             ("profile_version", "other"), ("schema_version", "other"),
                             ("clock_domain", "sim"), ("operation", "HALT"),
                             ("authorization_id", ""), ("authorization_id", " "),
                             ("sample_s", action["dispatch"]), ("sample_s", stamp-.001),
                             ("received", stamp+1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_action({**action, field: value}, caps, stamp, set())

    def test_offline_authorization_cannot_be_reused_across_trials(self):
        grants = set()
        caps = self.port.capabilities()
        first = dict(self.msg, received=self.msg["sample_s"]+.01)
        check_action(first, caps, first["sample_s"], grants)
        stamp = first["sample_s"]+1
        second = dict(first, command_id="two", trial_id="t2", task_id="task2", control_generation=2,
                      proof_id="next", sample_s=stamp, received=stamp+.01)
        with self.assertRaisesRegex(ValueError, "reused authorization"):
            check_action(second, caps, stamp, grants)
        check_action(dict(second, authorization_id="grant2"), caps, stamp, grants)

    def test_clock_bounds_and_deadlines(self):
        good = [(1.,1.0005,1.001)]*12
        self.assertLess(bounds(good)["error_s"],.001)
        for bad in ([], [(1.,2.,1.5)]*12, [(1.,1.1,1.2)]*12):
            with self.assertRaises(ValueError):
                bounds(bad)
        samples = [dict(wall_s=1.01),dict(wall_s=1.2)]
        self.assertTrue(proof_time(samples,dict(accepted_at=1.),1.21,.001))
        for start,end in ((1.0095,1.21),(1.,1.2001),(1.,2.1)):
            self.assertFalse(proof_time(samples,dict(accepted_at=start),end,.001))

    def test_stream_closes_on_invalid_or_incomplete_input(self):
        for data in (b"{}", b"[]\n", b"bad\n", b""):
            with self.assertRaises(ConnectionError):
                Inbox(io.BytesIO(data)).get()
        out = io.BytesIO()
        send(out,self.msg)
        self.assertEqual(Inbox(io.BytesIO(out.getvalue())).get(),self.msg)

    def test_pilot_does_not_use_injection_labels(self):
        for method in ("none","fixed"):
            self.assertEqual(choose(0.,False,method),"MISSING")
            self.assertEqual(choose(.20,True,method),"CONTINUE")
        self.assertEqual(choose(.01,True,"fixed"),"REGRASP")
        self.assertEqual(choose(.01,True,"none"),"HELP")
