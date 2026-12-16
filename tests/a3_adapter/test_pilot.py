"""Regression tests for the isolated P4 pad model and offline precheck."""
from pathlib import Path
import tempfile
import unittest

from tools.simulation.a3.paired import choose
from tools.simulation.a3.precheck import screen
from tools.simulation.a3.verify_paired import digest, verify_pads
import json


class PilotTest(unittest.TestCase):
    @staticmethod
    def action(name, side, state):
        return dict(action=name, pads=[dict(side=side, command=state,
                    constraint=state=="close", centre_m=[.1, .9, .04])])

    def test_early_open_without_recovery_stops(self):
        self.assertEqual(choose(.02, True, "none"), "HELP")
        self.assertEqual(choose(.02, True, "fixed"), "REGRASP")
        self.assertEqual(choose(.02, False, "fixed"), "MISSING")
        verify_pads([self.action("close", 0, "close"), self.action("inject", 0, "open")])

    def test_wrong_pad_or_retained_link_rejected(self):
        close = self.action("close", 0, "close")
        bad = self.action("release_0", 0, "open")
        bad["pads"][0]["constraint"] = True
        for tail in ([], [bad], [self.action("release_0", 1, "open")], [close]):
            with self.assertRaises(ValueError):
                verify_pads([close] + tail)

    def test_screen_keeps_every_case_and_rejects_changed_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path/"plan.json").write_text("{}")
            runs = []
            target = [[0., 0., 0.] for _ in range(8)]
            for tid, x, stages in (("a", .07, ["left"]), ("b", .081, ["left"]), ("c", 0., [])):
                folder = path/tid
                folder.mkdir()
                q = folder/"quality-input.json"
                sample = target[:6] + [[x, 0., 0.], target[7]]
                data = dict(shoulder_m=1., hem_m=1., targets_m=target, physical_anomaly=False,
                            required_stages=["left"], completed_stages=stages, rest_sim_s=0.,
                            samples=[dict(sim_s=i/10, positions_m=sample) for i in range(21)])
                q.write_text(json.dumps(data))
                trial = folder/"trial.json"
                trial.write_text(json.dumps({"files": {q.name: digest(q)}}))
                runs.append(dict(trial_id=tid, run_sha256=digest(trial), block_id=tid,
                                 condition="normal", method="none", reason="test"))
            evidence = dict(plan={}, runs=runs)
            result = screen(path, evidence)
            self.assertEqual((result["passed"],result["total"]), (1,3))
            self.assertEqual([r["precheck"]["reasons"] for r in result["rows"]], [[], ["sleeve"], ["order"]])
            self.assertTrue(all("quality" not in r for r in runs))
            q.write_text("{}")
            with self.assertRaisesRegex(ValueError, "changed precheck input"):
                screen(path, evidence)
