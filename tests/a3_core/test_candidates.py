"""The values below are dimensionless test channels, without real device semantics."""
import unittest
from dataclasses import replace

from a3.core.candidates import Binding, Context, screen
from a3.core.detectors import identity


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.binding = Binding("task", "decision", "frame5", "fixture/1", "table", "delta",
                               ("fixture-unit",), "shirt", "test-only")
        self.context = Context(4, 100., 99.5, 99.6, 1, 70., .10, .25, True, False, "scene/1",
                               "control/2", "rank/3", "calibration/2", ("test",), (-1.,), (1.,), .5)
        self.candidate = dict(candidate_id="A", channels=["test"], values=[.2],
                              units=["fixture-unit"], frame_id="table", action_schema="fixture/1",
                              representation="delta", rejection_reasons=[], prefix_duration_sim_s=.1,
                              score=.60, score_semantics="conditional_full_task_success",
                              policy_version="rank/3", calibration_ref="calibration/2",
                              continuation_version="control/2")

    def pick(self, proposals, *, overrides=None, ctx=None, mutate=None):
        response = dict(schema_version="recovery-contract/0.1-draft", task_id="task",
                        decision_id="decision", observation_id="frame5", goal="shirt",
                        evidence_scope="test-only", control_generation=4, profile_version="scene/1",
                        candidates=proposals)
        response.update(overrides or {})
        receipts = {c["candidate_id"]: dict(candidate_sha256=identity(
            [self.binding.__dict__, 4, "scene/1", c]), workspace_valid=True, speed_valid=True,
            path_valid=True, continuous=True) for c in proposals}
        if mutate:
            mutate(receipts, response)
        return screen(response, ctx or self.context, self.binding, receipts)

    def test_best_qualified_threshold_tie_and_independent_path_check(self):
        a = self.candidate
        b = dict(a, candidate_id="B", score=.9)
        self.assertEqual(self.pick([a]), ("A", "PREFLIGHT_ONLY"))
        self.assertEqual(self.pick([a, b])[0], "B")
        self.assertEqual(self.pick([dict(b, score=.6), a])[0], "A")
        self.assertEqual(self.pick([a, b], mutate=lambda r, d: r["B"].update(speed_valid=False))[0], "A")
        self.assertEqual(self.pick([a, b], mutate=lambda r, d: r.pop("B"))[0], "A")
        self.assertEqual(self.pick([a, b], mutate=lambda r, d: d["candidates"][1].update(
            values=[.3]))[0], "A")

    def test_no_silent_fallback_from_invalid_candidates(self):
        for change in (dict(score=.5999), dict(score_semantics="OOD"), dict(values=[1.1]),
                       dict(continuation_version="other"), dict(calibration_ref="other"),
                       dict(units=["unknown"]), dict(rejection_reasons=["PATH"]),
                       dict(prefix_duration_sim_s=.501)):
            with self.subTest(change=change):
                self.assertIsNone(self.pick([dict(self.candidate, **change)])[0])
        self.assertEqual(self.pick([self.candidate]*9)[1], "TOO_MANY_CANDIDATES")
        self.assertEqual(self.pick([self.candidate]*2)[1], "INVALID_SCHEMA")
        self.assertIsNone(self.pick([])[0])

    def test_identity_generation_freshness_and_budget_checks(self):
        for key in ("task_id", "observation_id", "decision_id", "goal", "profile_version",
                    "control_generation", "schema_version", "evidence_scope"):
            with self.subTest(key=key):
                self.assertIsNone(self.pick([self.candidate], overrides={key: "wrong"})[0])
        for changed in (dict(now_s=100.501), dict(stop_pending=True), dict(authority=False),
                        dict(cost=.25), dict(active_sim_s=299.95), dict(attempts=3),
                        dict(calibration_ref="")):
            with self.subTest(changed=changed):
                self.assertIsNone(self.pick([self.candidate], ctx=replace(self.context, **changed))[0])
