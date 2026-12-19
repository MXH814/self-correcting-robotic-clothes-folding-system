"""Negative T07 controls. Never use generated readings as physics evidence."""
import unittest
from copy import deepcopy

from a3.adapter.rest import SIDES, StopPort
from a3.core.fixtures import FakeClock
from tools.simulation.a3.exercise import Bench


class StopTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        names = [[str(i) for i in range(30)] for _ in SIDES]
        self.port = StopPort(names,self.clock,lambda:0.,lambda order:None)
        self.order = dict(operation="HALT",schema_version="folding-a3/1",source="simulation",
                          device_session=self.port.caps["device_session"], task_id=None,
                          control_generation=1, command_id="boot", stop_request_id="stop",
                          last_command_id=None, accepted_at=self.clock())
        self.port.send(self.order)
        self.assertEqual([m["event"] for m in self.port.poll()],["HALT_ACK"])

    def record(self, i, dt=.012):
        start = self.clock()
        self.clock.advance(dt)
        return dict(step=i,wall_s=self.clock(),begin_s=start,sim_s=i/60,step_fetched=True,
                    targets_match=True, **{side:dict(q_rad_s=[0.]*30,
                    tips_m=[[.025*j,0.,0.] for j in range(5)]) for side in SIDES})

    def test_step_floor_never_shortens_the_wall_window(self):
        self.port.minimum_rest_steps = 22
        for i in range(21):
            self.port.observe(self.record(i))
        self.assertIsNone(self.port.confirmed)
        self.port.observe(self.record(21))
        self.assertEqual(self.port.confirmed, "stop")
        self.port.send(dict(self.order, control_generation=2, stop_request_id="fast",
                            accepted_at=self.clock()))
        for i in range(22):
            self.port.observe(self.record(i, .003))
        self.assertIsNone(self.port.confirmed)
        for i in range(22, 36):
            self.port.observe(self.record(i, .003))
        self.assertEqual(self.port.confirmed, "fast")

    def test_interrupted_window(self):
        for i in range(17):
            row = self.record(i)
            if i==8:
                row["right"]["q_rad_s"][29]=-.0101
            self.port.observe(row)
        self.assertFalse(self.port.confirmed)
        for i in range(17,19):
            self.port.observe(self.record(i))
        self.assertEqual(self.port.confirmed,"stop")

    def test_thumb_opening_matters(self):
        for i in range(18):
            row=self.record(i)
            row["left"]["tips_m"][3][0] += .0001*i
            self.port.observe(row)
        self.assertIsNone(self.port.confirmed)

    def test_missing_tips(self):
        self.port.observe(self.record(1))
        row=self.record(2)
        row["right"]["tips_m"].pop()
        with self.assertRaises(ValueError):
            self.port.observe(row)

    def test_repeated_step(self):
        self.port.observe(self.record(0))
        with self.assertRaises(ValueError):
            self.port.observe(self.record(0))

    def test_deadline(self):
        self.clock.advance(.94)
        for i in range(18):
            self.port.observe(self.record(i))
        self.assertIsNone(self.port.confirmed)

    def test_readback_barrier_and_queue(self):
        for i in range(60):
            row = self.record(i)
            row["targets_match"] = i >= 15
            row["step_fetched"] = i < 15 or i >= 30
            if i==30:
                self.port.queue.append("pending")
            if i==45:
                self.port.queue.clear()
                self.port.active = "pending"
            self.port.observe(row)
        self.assertIsNone(self.port.confirmed)
        with self.assertRaises(ValueError):
            self.port.send(self.order)
        with self.assertRaises(ValueError):
            self.port.dispatch_one(lambda:True)

    def test_loss_during_adjustment_or_after_terminal(self):
        for moving in (True,False):
            with self.subTest(moving=moving), Bench() as x:
                x.start()
                if moving:
                    x.help()
                    x.command("TAKE_CONTROL")
                    x.wait("ASSISTING")
                    x.a.auto_finish = False
                    x.command("ADJUST",adjustment_id="realign")
                    x.until(lambda _: bool(x.gate.active))
                    self.assertEqual(x.gate.active["operation"],"ADJUST")
                else:
                    x.wait("COMPLETED","CONFIRMED")
                count=len(x.a.executed)
                old=deepcopy(next(m for m in x.feedback if m["event"]=="REST_SAMPLES"))
                x.a.connected=False
                x.step(2)
                x.a.connected=True
                x.a._feedback.append(old)
                x.step(4)
                v=x.view()
                self.assertEqual(v["state"],"FAILED" if moving else "COMPLETED")
                self.assertEqual(v["stop"],"UNCONFIRMED")
                self.assertEqual(v["authority"],"NONE")
                self.assertFalse(v["allowed"])
                self.assertEqual(len(x.a.executed),count)
