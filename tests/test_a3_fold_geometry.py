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
