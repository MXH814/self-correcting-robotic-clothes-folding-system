"""P4/T17 accounting tests. All rows below are invented within tests, never exported as runs."""
import unittest
from copy import deepcopy

from a3.core.detectors import identity
from a3.core.study import DESIGNS, pilot_draft
from a3.core.study import summarize, validate_plan, wilson


def plan(kind="pilot"):
    p = pilot_draft()
    if kind == "formal":
        p.update(study="formal", blocks=[], learner_sha256=identity("learner"),
                 sealed_split_sha256=identity("test"))
        for garment in ("u1", "u2"):
            for c in DESIGNS[kind][1]:
                for seed in range(10):
                    methods = list(DESIGNS[kind][0])
                    i = seed % 3
                    p["blocks"].append(dict(block_id=f"{garment}-{c}-{seed}", garment=garment,
                                            condition=c, order=methods[i:] + methods[:i], seed=seed))
    p["frozen"] = True
    for k in ("controller", "detector", "profile", "protocol"):
        p[k+"_sha256"] = identity(k)
    for b in p["blocks"]:
        b["snapshot_sha256"] = identity(b)
    return p


def records(p):
    d = identity(p)
    runs, reviews = [], []
    for b in p["blocks"]:
        for m in b["order"]:
            tid = b["block_id"] + "-" + m
            runs.append(dict(trial_id=tid, operator="test-runner", plan_sha256=d,
                             source="simulation", run_sha256=identity(tid),
                             **{k: b[k] for k in ("block_id", "garment", "condition",
                                                 "seed", "snapshot_sha256")},
                             method=m, outcome="COMPLETED", reason="GOAL",
                             action_started=True, stop_confirmed=True, help=False, manual=False,
                             attempts=0, local_recovery="NOT_APPLICABLE", physical_anomaly=False,
                             pre_injection_failure=False, method_failure=False, active_sim_s=20.,
                             wall_s=80., cost_usd=.02, mode="observable_only",
                             injection_receipt=identity("test-injection")))
            reviews.append(dict(trial_id=tid, run_sha256=identity(tid), reviewer="test-reviewer",
                                quality="PASS", evidence_sha256=identity([tid, "review"])))
    return runs, reviews


def cell(summary, method="none", condition="normal"):
    return next(row for row in summary["cells"]
                if row["method"] == method and row["condition"] == condition)


class TrialTests(unittest.TestCase):
    def test_empty_cells_never_imply_a_measured_zero_rate(self):
        for kind, target in (("pilot", 12), ("formal", 180)):
            report = summarize(kind)
            self.assertEqual(report["planned"], target)
            self.assertTrue(all(row["eligible"] == 0 and row["success_rate"] is None and
                                row["wilson95"] is None for row in report["cells"]))
            self.assertFalse(report["counts_and_reviews_complete"])
            self.assertIsNone(report["numerical_gates"])
        self.assertEqual(wilson(0, 0), None)
        self.assertEqual(wilson(10, 20), [.299298, .700702])
        with self.assertRaisesRegex(ValueError, "DRAFT"):
            validate_plan(pilot_draft())

    def test_completed_is_not_sufficient_and_missing_review_remains_in_denominator(self):
        p = plan()
        for change in (dict(help=True), dict(manual=True), dict(cost_usd=.251),
                       dict(attempts=4, method="fixed"), dict(stop_confirmed=False),
                       dict(active_sim_s=300.01), dict(physical_anomaly=True)):
            with self.subTest(change=change):
                runs, reviews = records(p)
                affected = "fixed" if "attempts" in change else "none"
                idx = int(affected == "fixed")
                runs[idx].update(change)
                result = cell(summarize("pilot", p, runs, reviews), affected)
                self.assertEqual(result["eligible"], 3)
                self.assertEqual(result["failed"], 1)
                self.assertEqual(result["success"], 2)
        report = summarize("pilot", p, runs, reviews[1:])
        self.assertEqual(cell(report)["not_assessed"], 1)
        self.assertEqual(cell(report)["unreviewed"], 1)
        self.assertFalse(report["counts_and_reviews_complete"])

    def test_exclusion_must_be_independent_and_cannot_hide_method_failure(self):
        p = plan()
        runs, reviews = records(p)
        runs[0].update(exclude_reason="environment", reproduction_sha256=identity("proof"))
        with self.assertRaisesRegex(ValueError, "UNREVIEWED_EXCLUSION"):
            summarize("pilot", p, runs, reviews)
        reviews[0].update(confirm_exclusion=True)
        with self.assertRaisesRegex(ValueError, "MISSING_PASSIVE"):
            summarize("pilot", p, runs, reviews)
        reviews[0].update(passive_reproduction_sha256=identity("retest"), review_reason="passive")
        result = summarize("pilot", p, runs, reviews)
        self.assertEqual(cell(result)["eligible"], 2)
        self.assertEqual(cell(result)["excluded"], 1)
        self.assertEqual(result["paired"][0]["n"], 2)
        runs[0].update(method_failure=True)
        with self.assertRaisesRegex(ValueError, "METHOD_FAILURE_RETAINED"):
            summarize("pilot", p, runs, reviews)

    def test_order_keys_hashes_and_identity_are_enforced(self):
        p = plan()
        runs, reviews = records(p)
        with self.assertRaisesRegex(ValueError, "ORDER"):
            summarize("pilot", p, runs[::-1], reviews)
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            summarize("pilot", p, runs + [runs[0]], reviews)
        with self.assertRaisesRegex(ValueError, "REVIEW_IDENTITY"):
            summarize("pilot", p, runs, [dict(reviews[0], reviewer=runs[0]["operator"])])
        for change in (dict(seed=500), dict(plan_sha256=identity("other")),
                       dict(snapshot_sha256=identity("other")), dict(source="synthetic"),
                       dict(garment="another"), dict(cost_usd=float("nan"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize("pilot", p, [dict(runs[0], **change)], [])
        with self.assertRaisesRegex(ValueError, "DUPLICATE_EVIDENCE"):
            summarize("pilot", p, [runs[0], dict(runs[1], run_sha256=runs[0]["run_sha256"])], [])

    def test_reserve_only_after_missing_pair_keeps_all_eligible_runs(self):
        p = plan()
        p["blocks"].append(dict(p["blocks"][0], block_id="reserve-1", reserve_for="P01",
                                seed=901, snapshot_sha256=identity("backup")))
        runs, reviews = records(p)
        with self.assertRaisesRegex(ValueError, "UNJUSTIFIED_RESERVE"):
            summarize("pilot", p, runs, reviews)
        runs[0].update(action_started=False, exclude_reason="asset",
                       reproduction_sha256=identity("missing"))
        reviews[0].update(confirm_exclusion=True)
        report = summarize("pilot", p, runs, reviews)
        self.assertEqual(cell(report)["eligible"], 3)
        self.assertEqual(cell(report, "fixed")["eligible"], 4)
        self.assertEqual(cell(report)["excluded"], 1)
        self.assertEqual(report["paired"][0]["n"], 3)

    def test_formal_failures_before_injection_and_paired_gates(self):
        p = plan("formal")
        runs, reviews = records(p)
        learned = [r for r in runs if r["method"] == "learned" and r["condition"] == "slip"]
        for r in learned[:11]:
            r.update(outcome="FAILED", method_failure=True, reason="PRE_INJECTION",
                     pre_injection_failure=True, injection_receipt=None)
        report = summarize("formal", p, runs, reviews)
        self.assertTrue(report["counts_and_reviews_complete"])
        self.assertEqual(report["numerical_gates"], dict(normal=True, offset=True, slip=False))
        result = cell(report, "learned", "slip")
        self.assertEqual(result["success"], 9)
        self.assertEqual(result["failure_reasons"], {"PRE_INJECTION": 11})
        self.assertEqual(result["by_garment"]["u1"]["success"], 0)
        self.assertEqual(report["paired"][-1]["losses"], 11)
        self.assertEqual(report["paired"][-1]["ties"], 9)
        partial = deepcopy(p)
        partial["blocks"] = partial["blocks"][:-1]
        with self.assertRaisesRegex(ValueError, "SHORTFALL"):
            validate_plan(partial)
