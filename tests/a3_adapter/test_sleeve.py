"""Protocol negative cases. These never enter the simulator evidence."""
from copy import deepcopy
from dataclasses import replace
from time import perf_counter
import unittest

from a3.adapter.rest import StopPort
from a3.adapter.sleeve import CAPABILITIES_SHA256, PROFILE, JOINTS, Permit, capabilities, sleeve_detector
from a3.core.assembly import capability_id, validate_simulation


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
