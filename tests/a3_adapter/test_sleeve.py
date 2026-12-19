"""Protocol negative cases. These never enter the simulator evidence."""
from copy import deepcopy
from dataclasses import replace
import sys
from time import perf_counter
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from a3.adapter.rest import StopPort
from a3.adapter.sleeve import CAPABILITIES_SHA256, PROFILE, JOINTS, Permit, capabilities, sleeve_detector
from a3.core.assembly import capability_id, validate_simulation
from a3.core.fixtures import FakeClock
from a3.core.runtime import Runtime
from a3.core.state import Task
from tools.simulation.a3 import live_scene


class SleeveProtocol(unittest.TestCase):
    def setUp(self):
        p = self.port = StopPort([JOINTS,JOINTS], perf_counter, lambda:0., lambda order:None)
        p.caps = capabilities("instance")
        p.generation, p.confirmed, p.window = 4, "stop", [dict(wall_s=10.)]
        self.permit = Permit(p)
        self.base = {k:p.caps[k] for k in ("source","schema_version","device_session","profile_version")}
        self.base.update(control_generation=4, task_id="task")
        self.permit.accept(dict(self.base, command_id="sense", operation="OBSERVE", sequence_no=1))
        self.obs = dict(observation_id="o", frame_id="f", clock_domain=p.caps["clock_domain"],
                        sim_time_s=3., read_sim_time_s=3., capture_wall_monotonic_s=10.1,
                        phase="LEFT_HOLD", stage="LEFT", expected_hold=True, garment="TCLC_018",
                        profile_version="shirt-1", goal="fold-tops/1", confidence=1., calibrated=True,
                        pose_valid=True, ready=True, inside_workspace=True, joints_finite=True,
                        queue_empty=True, segment_active=False, deviation_clear=True, embedding=[.7])
        proposal = dict(proposal_ref="path", observation_id="o", profile_version="shirt-1",
                        operation="NORMAL", duration_sim_s=.9, max_wall_s=3., bounds_checked=True,
                        path_checked=True, speed_checked=True, preconditions_met=True)
        self.obs["proposal"] = proposal
        self.permit.offer = self.obs
        self.order = dict(self.base, command_id="move", operation="NORMAL", sequence_no=2,
                          observation_id="o", capture_wall_monotonic_s=10.1, valid_until_wall_s=11.1,
                          proposal_ref="path", decision_id="d", stage="LEFT", phase="LEFT_HOLD",
                          duration_sim_s=.9, max_wall_s=3., clock_domain=p.caps["clock_domain"],
                          authorization_id="g", proof_id="stop")

    def test_pinned_profile_and_calibration(self):
        caps = self.port.caps
        detector = sleeve_detector()
        self.assertEqual(CAPABILITIES_SHA256, capability_id(caps))
        validate_simulation(detector, caps, capability_id(caps), PROFILE)
        with self.assertRaises(ValueError):
            validate_simulation(detector,caps,capability_id(caps),replace(PROFILE, attempts=2))
        for bad in (dict(caps,adapter_version="old"),dict(caps,can_measure_rest=False),
                    dict(caps,channels={}),dict(caps,operations=["HALT"])):
            with self.assertRaises(ValueError):
                validate_simulation(detector,bad,capability_id(bad),PROFILE)
        with self.assertRaises(ValueError):
            validate_simulation(detector,caps,"0"*64,PROFILE)
        with self.assertRaises(ValueError):
            validate_simulation(replace(detector,direction="above"),caps,capability_id(caps),PROFILE)

    def run_first_step(self, *, capture=10.1, camera=10.1, rest=10.1, delay=.020, gains=True,
                       action_delay=0.):
        clock = FakeClock()
        clock.now = 11.090
        p = self.port
        p.clock = clock
        p.stop_drive = Mock(return_value=None)
        p.window = [dict(wall_s=rest)]
        self.obs["capture_wall_monotonic_s"] = capture
        self.order.update(capture_wall_monotonic_s=capture, valid_until_wall_s=capture+1)
        arm = Mock()
        arm._articulation_view.set_gains.side_effect = lambda *a, **kw: clock.advance(delay)
        scene = live_scene.Sleeve.__new__(live_scene.Sleeve)
        scene.p, scene.permit, scene.left = p, self.permit, arm
        scene.camera_stamp, scene.drive, scene.aborted = camera, (1, 2), False
        scene.rows, scene.expected, scene.trace, scene.stops = [Mock(), Mock()], {}, [], []
        scene.matches, scene.step, scene.phys = Mock(return_value=True), Mock(), {"left": Mock()}

        def action(**kwargs):
            clock.advance(action_delay)
            return SimpleNamespace(**kwargs)

        modules = {"isaacsim.core.utils.types": SimpleNamespace(ArticulationAction=action),
                   "numpy": SimpleNamespace(abs=lambda _: SimpleNamespace(max=lambda: 0.))}
        with patch.dict(sys.modules, modules), patch.object(live_scene, "clock", clock):
            scene.command(self.order)
        if gains:
            arm._articulation_view.set_gains.assert_called_once()
        else:
            arm._articulation_view.set_gains.assert_not_called()
        return scene

    def assert_expired(self, scene):
        p = self.port
        scene.left.apply_action.assert_not_called()
        scene.step.assert_not_called()
        self.assertFalse(any("dispatch" in r or "step" in r for r in scene.trace))
        self.assertEqual(p.dispatches, [])
        self.assertIsNone(p.last)
        self.assertTrue(p.locked and scene.aborted)
        self.assertFalse(p.active or p.confirmed or p.queue or self.permit.offer)
        p.stop_drive.assert_called_once()
        rejected, = p.poll()
        self.assertEqual((rejected["event"], rejected["command_id"], rejected["reason_code"]),
                         ("REJECTED", "move", "DISPATCH_EXPIRED"))
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            self.permit.accept(self.order)
        # Even a new barrier and fresh offer cannot revive the spent authorization.
        p.confirmed, p.generation, p.window = "next", 5, [dict(wall_s=11.2)]
        self.permit.offer = dict(self.obs, capture_wall_monotonic_s=11.2)
        retry = dict(self.order, command_id="retry", sequence_no=3, control_generation=5,
                     capture_wall_monotonic_s=11.2, valid_until_wall_s=12.2, proof_id="next")
        self.permit.accept(retry)
        with self.assertRaisesRegex(ValueError, "GRANT"):
            self.permit.authorize(retry, 11.3)
        self.assertTrue(p.locked)

    def test_missing_input_invalidates_an_existing_offer(self):
        self.obs["input_error"] = "MISSING_SENSOR"
        self.permit.accept(self.order)
        with self.assertRaisesRegex(ValueError, "BAD_OBSERVATION"):
            self.permit.authorize(self.order, 10.2)
        self.assertIsNone(self.permit.offer)
        self.assertTrue(self.port.locked)
        self.assertEqual(self.port.dispatches, [])

    def test_first_write_within_all_deadlines(self):
        scene = self.run_first_step(delay=.005)
        scene.left.apply_action.assert_called_once()
        scene.step.assert_called_once()
        self.assertEqual(self.port.dispatches, ["move"])
        self.assertEqual([r["dispatch"] for r in scene.trace if "dispatch" in r], [11.095])
        self.assertFalse(self.port.locked)

    def test_command_expires_in_set_gains(self):
        self.assert_expired(self.run_first_step(camera=10.2, rest=10.2))

    def test_image_expires_in_set_gains(self):
        self.assert_expired(self.run_first_step(capture=10.2, rest=10.2))

    def test_rest_expires_in_set_gains(self):
        self.assert_expired(self.run_first_step(capture=10.2, camera=10.2))

    def test_expiry_during_action_construction_also_blocks_first_write(self):
        self.assert_expired(self.run_first_step(delay=.005, action_delay=.015))

    def test_halt_after_first_step_blocks_replay_even_with_new_proof(self):
        scene = self.run_first_step(delay=.005)
        scene.command(dict(self.base, operation="HALT", control_generation=5, sequence_no=3,
                           command_id="halt", stop_request_id="new", last_command_id="move"))
        self.assertTrue(scene.aborted and self.port.locked)
        self.assertIsNone(self.port.active)
        self.assertIn(self.order["authorization_id"], self.permit.grants)
        self.port.confirmed, self.port.window = "new", [dict(wall_s=11.2)]
        retry = dict(self.order, control_generation=5, command_id="retry", sequence_no=4,
                     capture_wall_monotonic_s=11.2, valid_until_wall_s=12.2, proof_id="new")
        with self.assertRaisesRegex(ValueError, "REPREPARE_SCENE"):
            scene.command(retry)
        scene.left.apply_action.assert_called_once()
        scene.step.assert_called_once()
        self.assertEqual(self.port.dispatches, ["move"])

    def test_expired_before_gain_change(self):
        self.assert_expired(self.run_first_step(camera=10.0, gains=False))

    def test_expired_recovery_fails_in_core_and_never_resumes(self):
        self.obs.update(embedding=[.01], deviation_clear=False)
        self.obs["proposal"]["operation"] = "RECOVERY"
        self.order.update(operation="RECOVERY", attempt=1, policy="fixed_diagnostic",
                          recovery_request_id="alert")
        scene = self.run_first_step()
        self.assertTrue(self.permit.recovered)
        self.assertFalse(self.port.dispatches)
        scene.left.apply_action.assert_not_called()
        transport = Mock()
        rt = Runtime(transport, self.port.caps, PROFILE, sleeve_detector(), self.port.clock,
                     Mock(), Mock(), "simulation", 3)
        rt.t = Task(task_id="task", state="RECOVERING", recovery="CHECK_PENDING", attempts=1)
        rt.halt, rt.inflight, rt.last_command = None, self.order, "move"
        rejected, = self.port.poll()
        rt.feedback(rejected)
        self.assertEqual((rt.t.state, rt.t.reason, rt.t.recovery), ("FAILED", "DISPATCH_EXPIRED", "UNCONFIRMED"))
        self.assertEqual(rt.allowed(), [])
        self.assertIsNone(rt.inflight)
        self.assertEqual(transport.send.call_args.args[0]["operation"], "HALT")
        self.assertEqual(rt.generation, 5)

    def test_equal_deadlines_and_clock_margin(self):
        self.assert_expired(self.run_first_step(delay=.009))

    def test_follow_up_without_proof_ignores_old_window(self):
        self.port.locked, self.port.confirmed = False, None
        self.order["proof_id"] = None
        scene = self.run_first_step(capture=10.2, camera=10.2, rest=8.)
        scene.left.apply_action.assert_called_once()
        self.assertEqual(self.port.dispatches, ["move"])

    def test_scope_replay_and_stale_generation(self):
        for key, value in (("source","synthetic"),("schema_version","old"),("device_session","other"),
                           ("sequence_no",1),("task_id","other"),("control_generation",3),
                           ("control_generation",True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.permit.accept({**self.order,key:value})
        self.permit.accept(self.order)
        with self.assertRaises(ValueError):
            self.permit.accept(dict(self.order,sequence_no=3))
        self.permit.authorize(self.order,10.2)
        self.assertFalse(self.port.locked)
        self.permit.offer = self.obs
        with self.assertRaisesRegex(ValueError,"GRANT"):
            self.permit.authorize(dict(self.order,proof_id=None),10.2)

    def test_device_rechecks_lease_proposal_and_proof(self):
        for key,value in (("proof_id","old"),("duration_sim_s",1.1),("authorization_id",""),
                          ("max_wall_s",30.),("proposal_ref","other"),("observation_id","other"),
                          ("clock_domain","sim"),("capture_wall_monotonic_s",10.2),("joint_target",[0.])):
            self.permit.offer = deepcopy(self.obs)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.permit.authorize({**self.order,key:value},10.2)
        self.permit.offer = self.obs
        with self.assertRaises(ValueError):
            self.permit.authorize(self.order,11.2)
        self.assertTrue(self.port.locked)
        self.assertEqual(self.port.dispatches,[])

    def test_halt_revokes_unused_proposal(self):
        self.permit.accept(dict(self.base,operation="HALT",control_generation=5,
                                command_id="halt",sequence_no=2))
        with self.assertRaisesRegex(ValueError,"NO_OFFER"):
            self.permit.authorize(self.order,10.2)

    def test_recovery_needs_new_proof_and_single_authorization(self):
        self.obs.update(embedding=[.01],deviation_clear=False)
        self.obs["proposal"]["operation"]="RECOVERY"
        recovery = dict(self.order,operation="RECOVERY",attempt=1,recovery_request_id="alert",
                        policy="fixed_diagnostic")
        self.permit.accept(recovery)
        self.permit.authorize(recovery,10.2)
        self.port.locked,self.port.confirmed=True,"stop2"
        self.permit.offer = self.obs
        with self.assertRaisesRegex(ValueError,"RECOVERY_BLOCKED"):
            self.permit.authorize(dict(recovery,authorization_id="new",proof_id="stop2"),10.3)
