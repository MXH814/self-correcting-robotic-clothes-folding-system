import runpy
import unittest

review = runpy.run_path("docs/assignment-3/evidence/hu/review.py")
audit = runpy.run_path("docs/assignment-3/evidence/hu/handoff-1216/audit.py")


def fixture():
    return dict(shoulder_m=1,hem_m=1,targets_m=[[0,0,0]]*8,rest_sim_s=0,
                physical_anomaly=False,required_stages=["L","R"],completed_stages=["L","R"],
                samples=[dict(sim_s=i/10,positions_m=[[0,0,0] for _ in range(8)])
                         for i in range(21)])


class Review(unittest.TestCase):
    def test_key_requires_trial_phase_and_ordered_frames(self):
        window = (dict(trial_id="trial"), dict(phase="hold", ids=["first", "last"]))
        expected = dict(trial_id="trial", phase="hold", ids=["first", "last"])
        check = audit["check_window_key"]
        check([window], {"W001": expected})
        for bad in ({}, {"W002": expected}, {"W001": dict(expected, trial_id="other")},
                    {"W001": dict(expected, phase="verify")},
                    {"W001": dict(expected, ids=["last", "first"])}):
            with self.subTest(key=bad), self.assertRaises(ValueError):
                check([window], bad)

    def test_missing_and_quality_failures(self):
        q = review["quality"]
        self.assertEqual(q(fixture())["quality"],"PASS")
        for key in fixture():
            x = fixture()
            del x[key]
            self.assertEqual(q(x)["quality"],"NOT_ASSESSED")
        for name, change in [("order",dict(completed_stages=["R","L"])),
                             ("physics",dict(physical_anomaly=True))]:
            self.assertIn(name,q(dict(fixture(),**change))["reasons"])
        x = fixture()
        for row in x["samples"]:
            row["positions_m"][6][1]=.081
        self.assertEqual(q(x)["reasons"],["sleeve"])
        x["samples"][0]["positions_m"][0][0]=float("nan")
        self.assertEqual(q(x)["quality"],"NOT_ASSESSED")

    def test_motion_drift_and_gaps(self):
        x = fixture()
        for i,s in enumerate(x["samples"]):
            s["positions_m"][1][2]=i*.002
        self.assertEqual(review["quality"](x)["reasons"],["span"])
        x["samples"][10]["sim_s"] += .01
        self.assertEqual(review["quality"](x)["quality"],"NOT_ASSESSED")

    def test_detection_denominators(self):
        def clip(name,label,**reports):
            return dict(trial_id=name,held_out=True,primary=label,legal_release=label=="normal",
                        reports=[(i/10,reports.get(str(i),"normal")) for i in range(-10,21)])
        data = [clip("a","normal",**{"1":"unknown","2":"slip"}),
                clip("b","slip",**{"10":"offset","11":"slip"}),
                clip("c","offset",**{"12":"offset"}),
                dict(primary="ambiguous",trial_id="d",reason="occlusion")]
        summary = review["detection"](data)
        self.assertFalse(summary["enough_counts"])
        self.assertEqual(summary["classes"]["normal"]["unknown_only"],0)
        self.assertEqual(summary["classes"]["slip"]["wrong_type"],1)
        self.assertEqual(summary["classes"]["offset"]["miss"],1)
        self.assertEqual(summary["classes"]["offset"]["late"],1)
        with self.assertRaises(ValueError):
            review["detection"](data+data)
