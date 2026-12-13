import unittest
from dataclasses import replace

from a3.core.detectors import Monitor, Registry, distance_detector, fixture_detector
from a3.core.replay import fit_rms

LEFT, RIGHT = "LEFT_SLEEVE_HOLD", "RIGHT_SLEEVE_HOLD"


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.method = fixture_detector()

    def test_selection_requires_registered_compatible_version(self):
        d = self.method
        registry = Registry(d)
        expected = dict(method=d.method, encoder=d.encoder, calibration=d.calibration,
                        context=d.context, source="synthetic")
        self.assertIs(registry.select(**expected), d)
        for key in expected:
            with self.subTest(key=key), self.assertRaises(ValueError):
                registry.select(**{**expected, key: "unknown"})
        with self.assertRaises(ValueError):
            registry.select(**{**expected, "source": "simulation"})
        with self.assertRaises(ValueError):
            Registry(d, d)
        for invalid in (dict(window=0), dict(direction="logit"),
                        dict(thresholds=((LEFT, float("nan")),)), dict(calibration="")):
            with self.assertRaises(ValueError):
                replace(d, **invalid)

    def test_window_continuity(self):
        mon = Monitor(replace(self.method, window=2))
        for frame, generation, phase, t, reason in [
                ("f1", 0, LEFT, 0.0, "WINDOW_WARMUP"),
                ("f2", 0, LEFT, 0.1, "OBSERVATION_OOD"),
                ("f2", 0, LEFT, 0.2, "DUPLICATE_OR_REORDERED_FRAME"),
                ("f3", 0, LEFT, 0.3, "WINDOW_WARMUP"),
                ("f4", 0, LEFT, 0.7, "WINDOW_WARMUP"),
                ("f5", 0, RIGHT, 0.8, "WINDOW_WARMUP"),
                ("f6", 1, RIGHT, 0.9, "WINDOW_WARMUP"),
                ("f7", 1, "RELEASE", 1.0, "UNSUPPORTED_PHASE")]:
            self.assertEqual(mon.observe_score("t", generation, phase, frame, t, 0.9).reason, reason)

    def test_input_and_score(self):
        row = dict(context_reference="fixture", encoder_reference="scalar/1", embedding=[1.0])
        self.assertEqual(self.method.features(row), (1.0,))
        for change in (dict(embedding=[]), dict(embedding=[True]), dict(embedding=[float("inf")]),
                       dict(encoder_reference="other"), dict(context_reference=None)):
            with self.assertRaises(ValueError):
                self.method.features({**row, **change})
        inverse = Monitor(replace(self.method, direction="below"))
        self.assertEqual(inverse.observe_score("t", 0, LEFT, "1", 0.0, 0.1).status, "ANOMALY")
        self.assertEqual(inverse.observe_score("t", 0, LEFT, "2", 0.2, 0.5).status, "NORMAL")
        self.assertEqual(inverse.observe_score("t", 0, LEFT, "3", 0.3, float("nan")).status, "UNKNOWN")

    def test_distance_thresholds_are_derived_from_separate_normal_windows(self):
        def rows(delta):
            return [dict(frame_id=str(i), phase=phase, generation=0, sim_time_s=i*0.1,
                         features=(i+delta,)*512)
                    for i, phase in enumerate([LEFT, LEFT, RIGHT, RIGHT])]
        d, maxima, centers = fit_rms(replace(self.method, window=2), rows(0),
                                     [("1", rows(1)), ("2", rows(2))])
        self.assertAlmostEqual(centers[LEFT][0], 0.5)
        self.assertAlmostEqual(centers[RIGHT][0], 2.5)
        self.assertAlmostEqual(maxima[0][LEFT], 1.0)
        self.assertAlmostEqual(dict(d.thresholds)[RIGHT], 2.0)
        self.assertGreater(d.score(LEFT, (6,)*512), 2.0)
        with self.assertRaises(ValueError):
            distance_detector({}, {}, context="x", encoder="y", window=1, max_gap_s=1.0)
