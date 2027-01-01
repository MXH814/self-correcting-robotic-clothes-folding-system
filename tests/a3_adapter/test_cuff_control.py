"""Bounds, invalid measurements and scope of the coupled-line correction."""
import unittest
from tools.simulation.a3.fold_motion import HOVER, PICK, RELEASE, left_lower, left_pick, sequence


class CuffControlTests(unittest.TestCase):
    def test_pick_tracks_local_geometry(self):
        cuff = [-.485, .614, .014]
        pick = left_pick(cuff)
        self.assertAlmostEqual(pick[0], -.478)
        self.assertAlmostEqual(pick[1], .602)
        self.assertEqual(pick[2], PICK[2])
        legs = list(sequence(docked_cuff=cuff, follow_cuff=True))
        self.assertEqual(legs[0].targets[0], pick)
        self.assertEqual(legs[2].targets[0], (*pick[:2], HOVER[2]))
        self.assertEqual(legs[7:], list(sequence())[7:])

    def test_static_and_recovery_unchanged(self):
        old = list(sequence(docked_cuff=[-.495,.61,.014]))
        self.assertEqual(old[0].targets[0], PICK)
        self.assertAlmostEqual(old[4].targets[0][0], RELEASE[0][0]+.025)
        self.assertEqual(list(sequence(.004)), list(sequence(.004, follow_cuff=True)))

    def test_release_feedback_and_bounds(self):
        pad = [.163, .992, .145]
        self.assertEqual(left_lower(pad,[.10,.95,.14]), (.234,1.023,.052))
        self.assertEqual(left_lower(pad,[.18,1.01,.14]), (.211,1.006,.052))
        a = left_lower(pad,[.149,1.0,.14])
        b = left_lower(pad,[.145,1.0,.14])
        self.assertAlmostEqual(b[0]-a[0], .004)
        self.assertEqual(a[1:], b[1:])

    def test_reject_missing_and_implausible_geometry(self):
        for value in (None, [0,0], [float('nan'),.610,.01], [-.1,.6,.02]):
            with self.assertRaises(ValueError):
                left_pick(value)
        for value in ([.1,.91,.14], [float('inf'),1.,.13], [.14,1.,.03], None):
            with self.assertRaises(ValueError):
                left_lower([.163,.992,.145], value)

    def test_pick_correction_is_bounded(self):
        for v in ([-.52,.56,.01],[-.44,.65,.04]):
            x,y,z = left_pick(v)
            self.assertLessEqual(abs(x-PICK[0]), .020001)
            self.assertLessEqual(abs(y-PICK[1]), .008001)
            self.assertEqual(z, PICK[2])
