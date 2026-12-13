"""Portable process tests. No adapter, journal or incoming request is sent to a child."""
import os
import tempfile
import time
import unittest
from dataclasses import replace
from functools import partial
from pathlib import Path

from a3.core import Engine
from a3.core.detectors import distance_detector, fixture_detector
from a3.core.fixtures import FakeAdapter, HOUSEHOLD, intent
from a3.core.isolated import IsolatedScorer
from a3.core.worker import score

PHASE = "LEFT_SLEEVE_HOLD"


def _hang(marker, phase, inputs):
    Path(marker).touch()
    time.sleep(15)
    return inputs[0]


def _crash(phase, inputs):
    os._exit(13)  # Test child only.


class IsolationTests(unittest.TestCase):
    def submit(self, pool, detector, values, age=0.):
        return pool.submit(score, detector, PHASE, values, time.perf_counter()-age,
                           time.perf_counter).result(timeout=5)

    def test_spawned_rms_matches_direct_score_and_reuses_worker(self):
        pool = IsolatedScorer()
        self.addCleanup(pool.shutdown)
        detector = distance_detector({PHASE: [.2]*512}, {PHASE: .4}, context="test",
                                     encoder="fixed", window=5, max_gap_s=.2)
        first = self.submit(pool, detector, (.4,)*512)
        self.assertIsNone(first.error)
        self.assertAlmostEqual(first.raw, detector.score(PHASE, (.4,)*512))
        proc = pool._process
        second = self.submit(pool, detector, (.8,)*512)
        self.assertAlmostEqual(second.raw, .6)
        self.assertIs(proc, pool._process)
        self.assertTrue(proc.is_alive())

    def test_conservative_inference_entry_before_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp)/"entered"
            hanging = replace(fixture_detector(), score=partial(_hang, str(marker)))
            pool = IsolatedScorer()
            try:
                result = self.submit(pool, hanging, (.1,), age=1.01)
                self.assertEqual(result.error, "STALE_AT_INFERENCE")
                self.assertFalse(marker.exists())
            finally:
                pool.shutdown()

    def test_child_failure_cannot_publish_a_score_or_poison_replacement(self):
        pool = IsolatedScorer()
        self.addCleanup(pool.shutdown)
        result = self.submit(pool, replace(fixture_detector(), score=_crash), (.1,))
        self.assertEqual(result.error, "INFERENCE_FAILED")
        self.assertIsNone(result.raw)
        self.assertIsNone(pool._process)
        self.assertEqual(self.submit(pool, fixture_detector(), (.2,)).raw, .2)

    def test_overdue_process_has_exited_before_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp)/"entered"
            hanging = replace(fixture_detector(), score=partial(_hang, str(marker)))
            pool = IsolatedScorer()
            try:
                result = self.submit(pool, hanging, (.1,))
                self.assertTrue(marker.exists())
                self.assertEqual(result.error, "DECISION_TIMEOUT")
                self.assertIsNotNone(result.stopped_at)
                self.assertIsNone(result.raw)
                self.assertIsNone(pool._process)
                self.assertEqual(self.submit(pool, fixture_detector(), (.3,)).raw, .3)
            finally:
                pool.shutdown()

    def test_pause_interrupts_running_isolated_score_without_waiting_for_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp)/"entered"
            hanging = replace(fixture_detector(), score=partial(_hang, str(marker)))
            clock = time.perf_counter
            device = FakeAdapter(clock)
            with Engine(device, clock=clock, detector=hanging, isolate=True) as engine:
                def until(condition):
                    deadline = clock()+4
                    while not condition():
                        self.assertLess(clock(), deadline)
                        engine.heartbeat(HOUSEHOLD)
                        engine.tick()
                        engine.wait_for_work(.01)
                rt = engine._rt
                until(lambda: "START" in rt.allowed())
                engine.submit(intent({}, "START", profile_version="shirt-1", prepared=True),
                              HOUSEHOLD)
                until(marker.exists)
                pending = rt.pending["future"]
                engine.submit(intent(rt.view(), "PAUSE"), HOUSEHOLD)
                engine.tick()
                self.assertEqual(device.sent[-1]["operation"], "HALT")
                self.assertEqual(rt.t.state, "PAUSED")
                self.assertEqual(pending.result(timeout=2).error, "REVOKED")
                until(lambda: rt.stop == "CONFIRMED")
                self.assertFalse(device.executed)
                self.assertIsNone(engine._executor._process)
                self.assertEqual(rt.t.unusable, 0)
