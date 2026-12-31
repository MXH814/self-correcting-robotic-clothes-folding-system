"""Real observation -> isolated scorer -> SQLite. Only the physical rig and RGB are fixtures."""
import argparse
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

import numpy as np

from a3.adapter import fold, sleeve
from a3.core.isolated import IsolatedScorer
from a3.core.ledger import Ledger, read_record
from a3.core.runtime import Runtime
from a3.core.state import Task
from tools.simulation.a3.fold_motion import Leg
from tools.simulation.a3.live_media import RESOLUTION
from tools.simulation.a3.verify_frames import verify_frames
from tools.simulation.a3.verify_rest import check
from tools.simulation.a3.whole_scene import Whole

ERRORS = {"OUTSIDE_CUFF": "ORIGINAL_CUFF_UNCONFIRMED",
          "MISSING_MATERIAL_POINTS": "MATERIAL_TRACKING_UNAVAILABLE",
          "MISSING_SENSOR": "GRASP_SENSOR_UNAVAILABLE"}


def delay_at_least(seconds):
    # On Windows the fixture's sleep may finish a few milliseconds early.
    # Measure the injected delay against the same clock as the trace.
    deadline = perf_counter() + seconds
    while (remaining := deadline - perf_counter()) > 0:
        sleep(max(remaining, .001))


class Rig:
    def __init__(self, path, journal, scorer, fault=None):
        self.sim = 1.
        self.seq = 0
        self.feedback = []
        self.task = uuid4().hex
        self.fault = fault
        self.delay = 0.
        caps = fold.capabilities("fixture")
        rt = self.rt = Runtime(Mock(), caps, sleeve.PROFILE, fold.fold_detector(), perf_counter,
                               scorer, journal, "simulation", 0)
        missing = fault == "MISSING_SENSOR"
        rt.t = Task(owner="local-home", task_id=self.task, request_id=uuid4().hex,
                    state="RUNNING" if missing else "RECOVERING", stage="LEFT",
                    recovery=None if missing else "CHECK_PENDING", attempts=0 if missing else 1)
        rt.stop, rt.halt = "CONFIRMED", None
        if not missing:
            rt.verifying = dict(finish_sim_s=1., phase="LEFT_HOLD")
            rt.last_command = "fixture-regrasp"
        rt._device_scope = (self.task, rt.generation)
        rt.adapter.reset_mock()
        rt.log("VALIDATION_ACCEPTED", origin="START")
        scene = self.scene = Whole.__new__(Whole)
        scene.out, scene.trace = path, []
        scene.permit = SimpleNamespace(task=self.task, recovered=not missing)
        scene.p = SimpleNamespace(order={"operation":"OBSERVE", "command_id":"initial"}, caps=caps, active=None, queue=[],
                                  sim_clock=lambda:self.sim, emit=self.emit)
        scene.cursor = 0
        scene.steps = [Leg("LEFT", "approach" if missing else "transfer", {}, hold=not missing)]
        scene.sensor_available = not missing
        scene.step = Mock()
        scene.baseline = np.zeros((2, 30))
        scene.positions = lambda:np.ones((2, 30))
        scene.expected = {}
        scene.matches = lambda _:True
        scene.arms = [SimpleNamespace(get_cur_ee_pos=lambda:([0., .8, .2], None))]*2
        scene.offer = Mock()
        frame = np.zeros((*RESOLUTION[::-1], 3), dtype=np.uint8)
        frame[:, :, 1] = 160
        scene.camera = SimpleNamespace(get_rgb_graph=lambda:frame)
        scene.video = SimpleNamespace(capture=lambda *_:delay_at_least(self.delay))
        pad = [-.47, .60, .21]
        scene.pads = SimpleNamespace(pads=[SimpleNamespace(Get=lambda:pad)])
        mesh = np.full((9844, 3), [0., .8, .026])
        scene.flat = mesh.copy()
        scene.flat[:12] = [-.47, .60, .02]
        scene.contour = SimpleNamespace(ref={"initial_m":[None]*6+[scene.flat[0].tolist()]})
        scene.original_cuff = None if fault == "MISSING_MATERIAL_POINTS" else tuple(range(12))
        if fault != "OUTSIDE_CUFF":
            scene.flat[4000:4012] = [-.448, .60, .02]
        scene.patches = {0:list(range(4000,4012))}
        mesh[:12] = [-.47, .60, .19]
        mesh[4000:4012] = [-.47, .60, .194]
        scene.vertices = lambda:mesh

    def emit(self, event, **details):
        rt = self.rt
        self.seq += 1
        msg = dict(event=event, sequence_no=self.seq, schema_version=rt.caps["schema_version"],
                   source="simulation", device_session="fixture", command_id=self.scene.p.order["command_id"],
                   device_sim_s=self.sim, task_id=self.task, control_generation=rt.generation, **details)
        self.feedback.append(msg)
        if event != "OBSERVATION":
            rt.feedback(msg)

    def observe(self, delayed=False):
        rt, scene = self.rt, self.scene
        self.delay = .42 if delayed else 0.
        self.sim += .1
        order = rt._order("OBSERVE", requested_at=perf_counter(), purpose="VERIFY" if rt.verifying else "MONITOR")
        scene.trace.append(dict(order=order))
        self.emit("HEARTBEAT")
        scene.observe(order)
        observation = self.feedback[-1]["observation"]
        self.emit("HEARTBEAT")
        if delayed:
            # Occupy the real scorer's single worker before it can enter inference.
            rt.executor._supervisor.submit(delay_at_least, .72)
        rt._observation(observation)
        while rt.pending:
            self.emit("HEARTBEAT")
            rt.watchdog()
            rt._check_worker()
            if rt.pending:
                sleep(.01)
        check(not rt.lost and rt.accepted is None and rt.inflight is None, "lost link or motion")
        return observation

    def events(self):
        return self.rt.ledger.incremental("local-home", 0, self.task)[0]

    def reconcile(self):
        return verify_frames(self.scene.trace, self.feedback, self.events(),
                             {p.name for p in self.scene.out.glob("*.png")})

    def stop(self):
        # Feed a synthetic zero-speed window through the same identity and timing checks.
        rt = self.rt
        self.scene.p.order = halt = rt.halt
        check("TAKE_CONTROL" not in rt.allowed(), "control before stop")
        self.emit("HALT_ACK", stop_request_id=halt["stop_request_id"])
        check(rt.stop == "STOPPING" and "TAKE_CONTROL" not in rt.allowed(), "ACK treated as rest")
        sleep(.12)
        samples = [dict(wall_s=halt["accepted_at"]+.015*i, velocities=dict.fromkeys(rt.caps["channels"], 0.))
                   for i in range(8)]
        self.emit("REST_SAMPLES", samples=samples, clock_domain=rt.caps["clock_domain"],
                  stop_request_id=halt["stop_request_id"], last_command_id=rt.last_command,
                  barrier_installed=True, queue_empty=True, segment_active=False)
        check(rt.stop == "CONFIRMED", "fixture stop rejected")

    def operations(self):
        return [call.args[0]["operation"] for call in self.rt.adapter.send.call_args_list]


def timing(path, delayed):
    with closing(Ledger()) as journal, ClosingScorer() as scorer:
        rig = Rig(path, journal, scorer)
        rt = rig.rt
        scorer.prewarm(rt.detector).result(timeout=10)
        for wait in ([False, False, True, True, True] if delayed else [False]*3):
            rig.observe(wait)
            if wait:
                check(rt.t.clear.count == 0 and rt.t.recovery != "HELD", "stale VERIFY")
        scores = rig.reconcile()
        events = rig.events()
        failures = [e["details"] for e in events if e["event"] == "UNUSABLE"]
        verified = [e for e in events if e["event"] == "RECOVERY_VERIFIED"]
        if delayed:
            check(not verified and rt.t.reason == "THREE_UNUSABLE" and rt.t.state == "WAITING_ASSISTANCE"
                  and rig.operations() == ["HALT"], "missing stop/help")
            check([r["count"] for r in failures] == [1,2,3]
                  and all(r["reason"] == "STALE_AT_INFERENCE" for r in failures), "error details")
            for row in scores[-3:]:
                check(.42 <= row["video_at"]-row["saved_at"] < 1.
                      and .71 <= row["entered_at"]-row["submitted_at"] < 1.
                      and row["age_at_entry_s"] > 1. and not row["accepted"], "delay not exercised")
        else:
            check(rt.t.state == "RUNNING" and rt.t.recovery == "HELD" and len(verified) == 1
                  and not failures and not rig.operations(), "fresh VERIFY failed")
        return dict(task=rig.task, scores=scores, unusable=failures, state=rt.t.state, reason=rt.t.reason,
                    recovery=rt.t.recovery, verified=len(verified), operations=rig.operations())


def assistance(path, fault):
    db = path/(fault+".sqlite3")
    with closing(Ledger(db)) as journal:
        rig = Rig(path, journal, Mock(), fault)
        rt = rig.rt
        obs = rig.observe()
        reason = ERRORS[fault]
        check(obs["input_error"] == fault and obs["ready"] and rt.t.reason == reason
              and rt.t.state == "WAITING_ASSISTANCE" and rt.t.asked_help, "wrong assistance")
        check(rt.t.help_observation_id == obs["observation_id"] and rig.operations() == ["HALT"], "cause")
        rig.stop()
        waiting = rt.view()
        rt.accept_intent(dict(action="TERMINATE", request_id=uuid4().hex, idempotency_key=uuid4().hex),
                         "local-home", "")
        rig.stop()
        check(rig.operations() == ["HALT","HALT"] and not rt.allowed(), "additional command")
        rig.reconcile()
    record = read_record(db, "local-home", rig.task)
    final = record["view"]
    origin, = [e["details"] for e in record["events"] if e["event"] == "OBSERVATION"]
    check(origin["input_error"] == fault and origin["input_reason"] == reason
          and final["help_reason"] == reason and final["help_observation_id"] == origin["observation_id"]
          and final["state"] == "TERMINATED" and final["reason_code"] == "USER_TERMINATED"
          and final["result"]["quality"] == "NOT_ASSESSED" and record["read_only"], "reopen mismatch")
    return dict(task=rig.task, fault=fault, reason=reason, observation=origin["observation_id"],
                waiting=waiting, operations=rig.operations(), reopened=final["state"])


class ClosingScorer(IsolatedScorer):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.shutdown()


class CameraLease(unittest.TestCase):
    def test_fresh_and_delayed_verify(self):
        with TemporaryDirectory() as tmp:
            for delayed in (False, True):
                timing(Path(tmp), delayed)

    def test_help_and_reopen(self):
        with TemporaryDirectory() as tmp:
            for fault in ERRORS:
                with self.subTest(fault=fault):
                    assistance(Path(tmp), fault)

    def test_unclassified_error_stops(self):
        with TemporaryDirectory() as tmp, closing(Ledger()) as journal:
            rig = Rig(Path(tmp), journal, Mock(), "MISSING_SENSOR")
            rt = rig.rt
            with unittest.mock.patch.object(rt, "_observation") as observe:
                obs = rig.observe()
            observe.assert_called_once()
            rt._observation(dict(obs, input_error={"detail":"not an error code"}))
            self.assertEqual(rt.t.reason, "GRASP_EVIDENCE_INVALID")
            self.assertEqual(rig.operations(), ["HALT"])

    def test_verify_trace_mutations(self):
        with TemporaryDirectory() as tmp, closing(Ledger()) as journal, ClosingScorer() as scorer:
            rig = Rig(Path(tmp), journal, scorer)
            scorer.prewarm(rig.rt.detector).result(timeout=10)
            for _ in range(3):
                rig.observe()
            rig.reconcile()
            for key, value in (("started_at",0.), ("age_at_entry_s",.5),
                               ("observation_id","wrong"), ("capture_wall_monotonic_s",0.)):
                events = deepcopy(rig.events())
                next(e["details"] for e in events if e["event"]=="SCORE_FINISHED")[key] = value
                with self.subTest(field=key), self.assertRaises(ValueError):
                    verify_frames(rig.scene.trace, rig.feedback, events, {p.name for p in Path(tmp).glob("*.png")})
            next(t for t in rig.scene.trace if "rgb" in t)["camera_start"] += .01
            with self.assertRaises(ValueError):
                rig.reconcile()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir()
    report = dict(fixture="controlled RGB, contact and stop samples, real isolated scoring and SQLite",
                  fresh=timing(args.out, False), delayed=timing(args.out, True),
                  assistance=[assistance(args.out, fault) for fault in ERRORS])
    (args.out/"cases.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
