"""CPU-only trajectory/mesh tests, independent of the Isaac SDK."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys

import numpy as np

from tools.simulation.a3 import whole_scene
from tools.simulation.a3.fold_motion import Leg, Motion, check_path, sequence
from tools.simulation.a3.fold_quality import Contour, ORIGIN, CELL, sane
from tools.simulation.a3.verify_fold import verify_pads


class IsolatedAssembly(unittest.TestCase):
    def test_no_docs_tree_needed_for_rig_or_online_grading(self):
        import json
        from pathlib import Path
        import subprocess
        from tempfile import TemporaryDirectory
        from tools.simulation.a3.landmarks import reference_from_initial

        ref = reference_from_initial([[-.18, 1., .02], [.18, 1., .02], [-.18, .5, .02],
                 [.18, .5, .02], [0., 1., .02], [0., .5, .02], [-.47, .6, .02], [.47, .6, .02]])
        data = dict(ref, rest_sim_s=1., completed_stages=ref["required_stages"], physical_anomaly=False,
                    hem_skew_mm=0., thickness_mm=12.,
                    samples=[dict(sim_s=1+(1+i*5)/60, positions_m=ref["targets_m"]) for i in range(25)])
        repo = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for tree in ("a3", "tools/simulation/a3"):
                for f in (repo/tree).rglob("*.py"):
                    dest = root/f.relative_to(repo)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(f.read_bytes())
            program = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tools.simulation.a3.fold_quality import assess
assert not Path("docs").exists() and "numpy" not in sys.modules
assert assess(json.load(sys.stdin))["quality"] == "PASS"
sys.path.append(sys.argv[2])
from tools.simulation.a3.whole_scene import Whole, EXTRA_FILES
assert not any(p.startswith("docs/") for p in EXTRA_FILES)
"""
            subprocess.run([sys.executable, "-I", "-S", "-B", "-c", program, str(root),
                            str(Path(np.__file__).resolve().parents[1])],
                           input=json.dumps(data), text=True, check=True, cwd=root, timeout=30)


class ContourTests(unittest.TestCase):
    def raster(self, faces, points):
        c = Contour.__new__(Contour)
        c.faces = np.array(faces, dtype=int)
        return c.project(np.array(ORIGIN)+np.array(points)*CELL)

    def test_triangle_union_is_winding_and_overlap_invariant(self):
        square = [[0, 0], [10, 0], [10, 10], [0, 10]]
        a = self.raster([[0, 1, 2], [0, 2, 3]], square)
        b = self.raster([[3, 1, 0], [3, 2, 1], [2, 1, 0]], square)
        self.assertTrue(np.array_equal(a, b))
        self.assertEqual(int(a.sum()), 100)
        self.assertTrue(a[:10,:10].all())

    def test_degenerate_faces_fill_no_area(self):
        a = self.raster([[0, 1, 2]], [[4, 4], [6, 6], [8, 8]])
        self.assertFalse(a.any())
        with self.assertRaisesRegex(ValueError, "EMPTY_MASK"):
            Contour.centre(a)

    def test_invalid_geometry_fails_closed(self):
        mesh = np.full((9844,3), [0., .8, .02])
        self.assertTrue(sane(mesh))
        self.assertFalse(sane(mesh[:5]))
        for bad in (np.nan, 2., -.02):
            mesh[1, 2] = bad
            self.assertFalse(sane(mesh))
            with self.assertRaises(ValueError):
                Contour(mesh, np.array([[0, 1, 2]]))

    def test_centroid_and_iou_are_independent(self):
        a = np.zeros((100, 100), dtype=bool)
        a[2:32, 20:60] = True
        b = np.roll(a, 3, axis=0)
        self.assertAlmostEqual(np.linalg.norm(Contour.centre(a)-Contour.centre(b)), 3*CELL)
        self.assertLess((a&b).sum()/(a|b).sum(), .85)


class BoundedMotion(unittest.TestCase):
    def setUp(self):
        self.start = np.zeros((2, 30), dtype=np.float32)
        self.limits = np.broadcast_to([-1.5, 1.5], (2, 30, 2))
        self.motion = Motion.__new__(Motion)
        self.motion.limits = self.limits
        self.motion.postures = {"open": self.start.copy(), "close": self.start+.85}

    def test_both_arms_bounds_speed_and_finiteness(self):
        rows = np.zeros((60, 2, 30))
        check_path(self.start, rows, self.limits)
        for i in (0, 1):
            for j, value in ((0, .043), (5, -.043), (6, .101), (29, np.nan), (20, 1.6)):
                bad = rows.copy()
                bad[0, i, j] = value
                with self.assertRaises(ValueError):
                    check_path(self.start, bad, self.limits)
        for length in (0, 61):
            with self.assertRaises(ValueError):
                check_path(self.start, np.zeros((length, 2, 30)), self.limits)

    def test_only_one_bounded_regrasp_and_return_to_lift(self):
        goal = self.start.copy()
        goal[0, :6] = .41
        self.motion._move = Mock(return_value=goal[None])
        rows, grasp = self.motion.retry(self.start, np.array([-.46, .615, .021]))
        self.assertTrue(0 < grasp < len(rows) <= 60)
        self.assertTrue(np.array_equal(rows[:, 1], np.zeros((len(rows), 30))))
        self.assertTrue(np.array_equal(rows[-1, 0, :6], self.start[0, :6]))
        self.assertTrue(np.all(rows[-1, 0, 6:] > .8))
        for p in ([0., .5, .02], [-.46, .60, .20], [np.nan, .62, .02]):
            with self.assertRaisesRegex(ValueError, "RETRY_OUTSIDE_PATCH"):
                self.motion.retry(self.start, np.array(p))
        self.motion._move.assert_called_once()

    def test_retry_cannot_skip_a_stage_or_change_hands(self):
        route = list(sequence())
        retry = list(sequence(.012))
        self.assertEqual([(v.stage,v.name,v.sides) for v in route], [(v.stage,v.name,v.sides) for v in retry])
        self.assertEqual([r.sides for r in route if r.hand == "open"], [(0,), (1,), (0,1)])
        self.assertEqual([r.stage for r in route if r.name == "clear"], ["LEFT", "RIGHT", "FINISH"])

    def test_inboard_compensation_is_limited_to_the_recovered_sleeve(self):
        def lower(x):
            return [leg.targets for leg in sequence(x) if leg.name == "lower"]
        normal = lower(None)
        for shift, expected in [(-.010,.211), (.010,.221), (.060,.225)]:
            left, right = lower(shift)
            self.assertAlmostEqual(left[0][0], expected)
            self.assertEqual(right, normal[1])
        with self.assertRaises(ValueError):
            lower(float("nan"))

    def test_drop_requires_elevated_patch_and_matching_pad_tick(self):
        moves = [dict(command="lift", steps=59, leg="lift", stage="LEFT")]
        centre = [-.46, .6, .21]
        proof = dict(command="lift", sim_s=5., pad_m=centre, before_slip=[-.46, .6, .19])
        row = dict(command="lift", step=36, sim_s=5., injected=True,
                   pad=dict(side=0, command="open", centre_m=centre, constraint=False))
        tick = dict(command="lift", step=36, sim_s=5.+1/60, target=[])
        verify_pads([proof, row, tick], moves, True)
        for wrong in (dict(proof, before_slip=[-.46, .6, .02]), dict(proof, command="unrelated"),
                      dict(proof, pad_m=[-.2, .6, .21]), dict(proof, sim_s=4.)):
            with self.assertRaises(ValueError):
                verify_pads([wrong, row, tick], moves, True)
        for extra in (dict(row, step=35), dict(row, pad=dict(row["pad"], side=1)),
                      dict(row, pad=dict(row["pad"], constraint=True))):
            with self.assertRaises(ValueError):
                verify_pads([proof, extra, tick], moves, True)

    def test_expiry_during_sdk_preparation_never_moves_either_arm(self):
        scene = whole_scene.Whole.__new__(whole_scene.Whole)
        scene.steps = [Leg("LEFT", "grasp", {}, hand="close")]
        scene.index = scene.cursor = 0
        scene.deadline = 12.
        scene.p = SimpleNamespace(order={"operation":"NORMAL"}, active=None, locked=False)
        scene.rows = self.start[None]
        scene.arms = [Mock(), Mock()]
        scene.reject_expired = Mock()
        sdk = SimpleNamespace(ArticulationAction=Mock())
        for bound in (9., 9.4, 9.9):
            with patch.dict(sys.modules, {"isaacsim.core.utils.types": sdk}), patch.object(
                    whole_scene, "clock", return_value=10.):
                scene.advance(bound)
            scene.reject_expired.assert_called_with(10., bound)
            for arm in scene.arms:
                arm.apply_action.assert_not_called()


class PassiveSettling(unittest.TestCase):
    def scene(self, ticks):
        from a3.adapter.rest import channel_map
        names = [[str(i) for i in range(30)] for _ in range(2)]

        def row(i):
            side = dict(q_rad_s=[0.]*30, tips_m=[[j*.01, 0., 0.] for j in range(5)])
            return dict(step=i, sim_s=i/60, wall_s=10.+i*.01, begin_s=10.+i*.01-.009,
                        step_fetched=True, targets_match=True, left=side, right=side)

        scene = whole_scene.Whole.__new__(whole_scene.Whole)
        scene.trace = []
        scene.p = SimpleNamespace(confirmed="proof", locked=True, active=None, queue=[], names=names,
                                  caps={"channels":channel_map(names)}, rows=[row(i) for i in range(ticks)],
                                  window=[row(ticks-1)])
        scene.sample = Mock(side_effect=[row(i) for i in range(ticks, ticks+20)])
        return scene

    def test_align_two_stop_windows_without_retiming_or_truncating_either(self):
        from tools.simulation.a3.verify_fold import verify_settling
        for ticks in (22, 31, 36, 38):
            s = self.scene(ticks)
            old = s.p.window[-1]["wall_s"]
            with patch.object(whole_scene, "clock", return_value=10.5):
                self.assertTrue(s.settle_cuff("obs"))
            self.assertEqual(s.sample.call_count, max(0, 36-ticks))
            self.assertEqual((len(s.p.rows), s.p.window[-1]["wall_s"], s.p.confirmed), (ticks, old, "proof"))
            s.trace.append(dict(observation="obs", purpose="PREFLIGHT", sim_s=max(36, ticks)/60,
                                camera_start=10.5))
            record = dict(trace=s.trace, stops=[dict(order=dict(stop_request_id="proof"), rows=s.p.rows)])
            profile = dict(caps=s.p.caps, joint_names=s.p.names, preflight_steps=36)
            verify_settling(record, profile)
            s.trace[0]["rest_steps"] -= 1
            with self.assertRaises(ValueError):
                verify_settling(record, profile)

    def test_no_active_motion_or_expired_proof_during_wait(self):
        for change in (dict(locked=False), dict(confirmed=None), dict(active="motion"),
                       dict(queue=["command"]), dict(window=[{"wall_s":9.}])):
            s = self.scene(22)
            vars(s.p).update(change)
            with patch.object(whole_scene, "clock", return_value=10.5):
                self.assertFalse(s.settle_cuff("obs"))
            s.sample.assert_not_called()

    def test_motion_or_target_drift_rejects_preflight_before_capture(self):
        for drift in ("target", "joint", "late"):
            s = self.scene(22)
            bad = s.sample()
            if drift == "target":
                bad["targets_match"] = False
            elif drift == "joint":
                bad["left"]["q_rad_s"][0] = .011
            else:
                bad["wall_s"] = 12.
            s.sample = Mock(return_value=bad)
            s.p.order = {"operation":"HALT"}
            s.p.emit = Mock()
            s.acquire_frame = Mock()
            s.permit = SimpleNamespace(offer={"old":True})
            with patch.object(whole_scene, "clock", return_value=10.2):
                s.observe({"purpose":"PREFLIGHT", "operation":"OBSERVE"})
            self.assertIsNone(s.permit.offer)
            s.acquire_frame.assert_not_called()
            s.p.emit.assert_called_once_with("REJECTED", reason_code="PREFLIGHT_UNCONFIRMED")


class MaterialRecovery(unittest.TestCase):
    """Exercise real selection, observation, monitor and recovery decisions without the SDK."""
    def setUp(self):
        from a3.adapter import fold, sleeve
        from a3.core.fixtures import FakeClock
        from a3.core.runtime import Runtime
        from a3.core.state import Task
        from tempfile import TemporaryDirectory
        from pathlib import Path

        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        scene = self.scene = whole_scene.Whole.__new__(whole_scene.Whole)
        scene.out = Path(root.name)
        scene.p = SimpleNamespace(active="first", sim_clock=lambda: 1.)
        scene.trace, scene.left_pinches, scene.patches = [], [], {}
        scene.cursor = scene.index = 0
        scene.steps = [Leg("LEFT", "transfer", {}, hold=True)]
        scene.baseline = np.zeros((2,30))
        self.pad = np.array([-.47, .60, .022])
        self.initial = self.pad.copy()
        self.x = np.full((9844,3), [0., .8, .026])
        self.x[:12] = self.pad
        scene.flat = self.x.copy()
        scene.contour = SimpleNamespace(ref={"initial_m":[None]*6 + [self.pad.tolist()]})
        scene.vertices = lambda: self.x
        scene.pads = SimpleNamespace(pads=[SimpleNamespace(Get=lambda:self.pad)],
            command=lambda i, hand:dict(side=i, command=hand, constraint=hand=="close", centre_m=self.pad.tolist()))
        scene.change_pad(0, "close")
        self.x[:12] = [-.47, .60, .026]
        scene.change_pad(0, "open", True)
        scene.p.active = "retry"
        self.rt = Runtime(Mock(), fold.capabilities("device"), sleeve.PROFILE, fold.fold_detector(),
                          FakeClock(), Mock(), Mock(), "simulation", 0)
        self.rt.halt, self.rt.stop = None, "CONFIRMED"
        self.rt.t = Task(task_id="task", state="RECOVERING", recovery="CHECK_PENDING", attempts=1)
        self.rt.verifying = dict(finish_sim_s=1., phase="LEFT_HOLD")

    def retry(self, neighbour, lift, missing=False):
        scene, rt = self.scene, self.rt
        if neighbour:
            scene.flat[4000:4012] = self.initial + [.022,0,0]
        self.x[4000:4012] = self.pad
        scene.change_pad(0, "close")
        self.assertEqual(scene.original_cuff, tuple(range(12)))
        self.assertEqual(scene.patches[0], list(range(4000,4012)))
        if missing:
            scene.original_cuff = None
        self.pad[2] = .21
        self.x[4000:4012,2] = .194
        if lift:
            self.x[:12,2] = .19
        for k in range(3):
            key, t = str(k), 1.1+.1*k
            obs = dict(observation_id=key, sim_time_s=t, phase="LEFT_HOLD", expected_hold=True)
            scene.contact(self.x, np.ones((2,30)), obs, scene.steps[0])
            finding = rt.monitor.observe_score("task", rt.generation, "LEFT_HOLD", key, t, obs["embedding"][0])
            if k == 0 or rt.verifying:
                rt._decide(obs, finding, key)
            self.assertEqual(obs["hold"]["status"], "HELD" if neighbour and lift and not missing else "NOT_HELD")
            self.assertEqual(scene.trace[-1]["geometry"], key)
        events = [call.args[2] for call in rt.ledger.append.call_args_list]
        self.assertEqual([c.args[0]["operation"] for c in rt.adapter.send.call_args_list if
                          c.args[0]["operation"] != "HALT"], [])
        return events

    def test_wrong_cloth_rises_but_original_stays_on_table(self):
        events = self.retry(False, False)
        self.assertNotIn("RECOVERY_VERIFIED", events)
        self.assertEqual(self.rt.t.state, "WAITING_ASSISTANCE")
        self.assertEqual(self.rt.t.recovery, "UNCONFIRMED")

    def test_local_identity_alone_is_not_lift(self):
        self.assertNotIn("RECOVERY_VERIFIED", self.retry(True, False))
        self.assertEqual(self.rt.t.state, "WAITING_ASSISTANCE")

    def test_wrong_material_even_if_original_is_dragged_up(self):
        self.assertNotIn("RECOVERY_VERIFIED", self.retry(False, True))

    def test_missing_initial_evidence(self):
        self.assertNotIn("RECOVERY_VERIFIED", self.retry(True, True, missing=True))

    def test_neighbouring_pinch_preserves_and_raises_original(self):
        events = self.retry(True, True)
        self.assertEqual(events.count("RECOVERY_VERIFIED"), 1)
        self.assertEqual((self.rt.t.state, self.rt.t.recovery), ("RUNNING", "HELD"))
        contact, = self.scene.trace[-1]["contacts"]
        self.assertEqual(contact["original_indices"], list(range(12)))
        self.assertEqual(contact["indices"], list(range(4000,4012)))
        self.assertAlmostEqual(contact["original_m"][2], .19)
        self.assertAlmostEqual(contact["patch_m"][2], .194)
