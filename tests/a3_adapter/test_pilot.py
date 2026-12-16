"""Regression tests for the isolated P4 pad model and offline precheck."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from tools.simulation.a3.paired import check_sequence, choose, completed_stages
from tools.simulation.a3.precheck import METRICS, screen
from tools.simulation.a3.verify_paired import (
    ABS_TOL, CHECK_FIELDS, REFERENCE_FIELDS, digest, matches, verify_pads,
)


class ReplayTest(unittest.TestCase):
    def test_only_recomputed_finite_values_can_differ(self):
        ref = dict(shoulder_m=.3456792430793498, patches=[[1, 2]], required_stages=["left"])
        self.assertTrue(matches(dict(ref, shoulder_m=.34567924307934983), ref, REFERENCE_FIELDS))
        for change in (dict(shoulder_m=ref["shoulder_m"]+2*ABS_TOL), dict(shoulder_m=float("nan")),
                       dict(patches=[[True, 2]]), dict(required_stages=["right"])):
            self.assertFalse(matches({**ref, **change}, ref, REFERENCE_FIELDS))
        row = dict(cuffs_m={"hold": [[.1, .2, .3]]}, hold_rad=.1)
        actual = deepcopy(row)
        actual["cuffs_m"]["hold"][0][0] += ABS_TOL/2
        self.assertTrue(matches(dict(rows=[actual]), dict(rows=[row]), CHECK_FIELDS))
        actual["hold_rad"] += ABS_TOL/2
        self.assertFalse(matches(dict(rows=[actual]), dict(rows=[row]), CHECK_FIELDS))

    def test_precheck_keeps_decisions_and_inputs_exact(self):
        result = dict(quality="PASS", reasons=[], worst=dict(mean=.07))
        expected = dict(rows=[dict(trial_id="id", input_sha256="hash", precheck=result)],
                        passed=1, threshold=.08)
        actual = deepcopy(expected)
        actual["rows"][0]["precheck"]["worst"]["mean"] += ABS_TOL/2
        self.assertTrue(matches(actual, expected, METRICS))
        for path, value in [(("threshold",), .08+ABS_TOL/2), (("passed",), True),
                            (("rows", 0, "trial_id"), "other"), (("rows", 0, "input_sha256"), "other"),
                            (("rows", 0, "precheck", "quality"), "FAIL"),
                            (("rows", 0, "precheck", "reasons"), ["mean"]),
                            (("rows", 0, "precheck", "worst", "mean"), .07+2*ABS_TOL)]:
            with self.subTest(path=path):
                changed = deepcopy(actual)
                node = changed
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                self.assertFalse(matches(changed, expected, METRICS))

    @staticmethod
    def releases(*names):
        return [dict(action="release_"+name, start=2*i, end=2*i+1, sim_s=i, end_sim_s=i+.5)
                for i, name in enumerate(names)]

    def test_preserve_actual_order_and_multiplicity(self):
        required = ["left", "right", "hem"]
        valid = self.releases("0", "1", "hem")
        self.assertEqual(check_sequence(valid, required, "COMPLETED"), required)
        self.assertEqual(check_sequence([], required, "TERMINATED"), [])
        self.assertEqual(check_sequence(valid[:1], required, "FAILED"), ["left"])
        swapped = self.releases("1", "0", "hem")
        repeated = self.releases("0", "0", "1", "hem")
        self.assertEqual(completed_stages(swapped), ["right", "left", "hem"])
        self.assertEqual(completed_stages(repeated), ["left", "left", "right", "hem"])
        for events in (swapped, repeated, valid[:-1], valid[1:], self.releases("0", "hem"), []):
            with self.subTest(events=events), self.assertRaises(ValueError):
                check_sequence(events, required, "COMPLETED")

    def test_both_clocks_and_action_ends_are_required(self):
        left, right, hem = self.releases("0", "1", "hem")
        for change in (dict(start=.5), dict(sim_s=.1), dict(end=2), dict(end_sim_s=1),
                       dict(end=float("inf")), dict(end=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_sequence([left, {**right, **change}, hem], ["left", "right", "hem"], "COMPLETED")
        del hem["end_sim_s"]
        with self.assertRaises(ValueError):
            check_sequence([left, right, hem], ["left", "right", "hem"], "COMPLETED")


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

    def test_balanced_pad_commands_still_require_ordered_releases(self):
        left = [self.action("close", 0, "close"), self.action("release_0", 0, "open")]
        right = [self.action("close_right", 1, "close"), self.action("release_1", 1, "open")]
        hem = [dict(action=name, pads=[self.action(name, side, state)["pads"][0] for side in (0, 1)])
               for name, state in (("grasp_hem", "close"), ("release_hem", "open"))]
        verify_pads(left + right + hem, completed=True)
        for actions in (right + left + hem, left + left + right + hem, left + right):
            with self.assertRaises(ValueError):
                verify_pads(actions, completed=True)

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
