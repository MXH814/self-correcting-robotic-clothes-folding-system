"""Small contract tests. No SDK, renderer, GPU, or human approval is simulated."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from a3.adapter import fold, sleeve
from a3.core.assembly import capability_id, validate_simulation
from a3.core.detectors import Monitor
from a3.core.fixtures import FakeClock
from a3.core.runtime import Runtime
from a3.core.state import Task
from a3.gateway.server import with_camera
from tools.simulation.a3.fold_quality import STAGES, assess, bind_evaluation, measurements, publish


class FoldContract(unittest.TestCase):
    def test_no_substitution(self):
        caps = fold.capabilities("device")
        sensor = fold.fold_detector()
        self.assertEqual(fold.CAPABILITIES_SHA256, capability_id(caps))
        validate_simulation(sensor, caps, capability_id(caps), sleeve.PROFILE)
        for bad in (dict(caps, stages=["LEFT"]), dict(caps, assets=sleeve.ASSETS),
                    dict(caps, target="other"), dict(caps, grasp_model="other")):
            with self.assertRaises(ValueError):
                validate_simulation(sensor, bad, capability_id(bad), sleeve.PROFILE)
        for other in (replace(sensor, direction="above"), sleeve.sleeve_detector()):
            with self.assertRaises(ValueError):
                validate_simulation(other, caps, capability_id(caps), sleeve.PROFILE)

    def test_detector_checks_all_holds(self):
        for stage in fold.STAGES:
            monitor = Monitor(fold.fold_detector())
            for i, (raw, status) in enumerate(((.2, "NORMAL"), (.19, "ANOMALY"), (float("nan"), "UNKNOWN"))):
                self.assertEqual(monitor.observe_score("t", 1, stage+"_HOLD", str(i), i*.1, raw).status, status)

    def test_missing_before_first_hold_fences_motion(self):
        clock = FakeClock()
        clock.now = 1.
        adapter, worker = Mock(), Mock()
        caps = fold.capabilities("local")
        runtime = Runtime(adapter, caps, sleeve.PROFILE, fold.fold_detector(), clock, worker, Mock(),
                          "simulation", 0)
        runtime.halt = None
        runtime.stop = "CONFIRMED"
        runtime.t = Task(task_id="task", state="RUNNING", authority="AUTO")
        obs = dict(observation_id="1", frame_id="1", stage="LEFT", phase="OTHER", expected_hold=False,
                   clock_domain=caps["clock_domain"], sim_time_s=1., read_sim_time_s=1.,
                   capture_wall_monotonic_s=1., deviation_clear=True, profile_version="shirt-1",
                   garment="TCLC_018", goal="fold-tops/1", ready=True, queue_empty=True, confidence=1.,
                   calibrated=True, inside_workspace=True, pose_valid=True, joints_finite=True,
                   segment_active=False, input_error="MISSING_SENSOR")
        runtime._observation(obs)
        self.assertEqual(runtime.t.reason, "MODEL_OR_CALIBRATION_UNAVAILABLE")
        self.assertEqual(runtime.t.state, "WAITING_ASSISTANCE")
        worker.submit.assert_not_called()
        self.assertEqual([call.args[0]["operation"] for call in adapter.send.call_args_list], ["HALT", "HALT"])
        runtime.t.state, runtime.halt, runtime.stop = "TERMINATED", None, "CONFIRMED"
        self.assertFalse(runtime.allowed())


class Review(unittest.TestCase):
    def setUp(self):
        targets = [[.1, .9, .03] for _ in range(8)]
        self.data = dict(task_id="task", stop_request_id="stop", rest_sim_s=1.,
                         shoulder_m=.36, hem_m=.36, targets_m=targets, physical_anomaly=False,
                         completed_stages=STAGES.copy(), required_stages=STAGES.copy(),
                         hem_skew_mm=0., thickness_mm=10.,
                         samples=[dict(sim_s=1+(i*5+1)/60, positions_m=deepcopy(targets)) for i in range(25)])
        self.view = dict(state="COMPLETED", task_id="task", stop="CONFIRMED", pending_stop=False,
                         source="simulation", method="pad-contact/1",
                         result=dict(quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
        self.events = [dict(event="SEGMENT_FINISHED", details=dict(stage=s, stage_complete=True))
                       for s in fold.STAGES]
        self.events.append(dict(event="REST_CONFIRMED", state="COMPLETED", details=dict(
            evidence=dict(stop_request_id="stop", task_id="task", device_sim_s=1.))))

    def bind(self):
        return bind_evaluation(json.dumps(self.data).encode(), dict(view=self.view, events=self.events))

    def test_mean_peak_sleeve_step_and_span_are_distinct(self):
        review, result = self.bind()
        self.assertEqual((review["quality"], result["quality"]), ("PASS", "PASS"))
        self.data["samples"][-1]["positions_m"][-1][0] += .1
        _, result = self.bind()
        self.assertEqual(result["quality"], "FAIL")
        self.assertEqual(set(result["reasons"]), {"peak", "sleeve", "step", "span"})

    def test_measurement_gaps_remain_unassessed(self):
        for field in ("targets_m", "shoulder_m", "samples", "completed_stages", "physical_anomaly"):
            copy = deepcopy(self.data)
            del copy[field]
            self.assertEqual(assess(copy)["quality"], "NOT_ASSESSED")
        for bad in (self.data["samples"][:-1], self.data["samples"][::-1],
                    [self.data["samples"][0]]*25):
            self.assertEqual(assess(dict(self.data, samples=bad))["quality"], "NOT_ASSESSED")

    def goal_window(self):
        return [dict(event="OBSERVATION", details=dict(observation_id=str(i), stage="FINISH", phase="RELEASE",
                     visible_goal=True, released=True, clear=True, expected_hold=False,
                     iou=.86+i/100, centroid_error_w0=.04-i/1000, sim_time_s=i/10)) for i in range(11)]

    def test_release_window_cannot_be_spliced_or_repeated(self):
        result = assess(self.data)
        events = self.goal_window()
        stats = measurements(self.data, result, events)
        self.assertEqual((stats["iou"], stats["centroid_error_w0"]), (.86, .04))
        for key, value in (("visible_goal",False), ("released",False), ("clear",False), ("iou",.84),
                           ("observation_id","1"), ("sim_time_s",.55), ("centroid_error_w0",.051)):
            changed = deepcopy(events)
            changed[5]["details"][key] = value
            with self.assertRaisesRegex(ValueError, "MISSING_RELEASE_WINDOW"):
                measurements(self.data, result, changed)

    def test_publish_is_bound_to_frozen_target_and_confirmed_terminal(self):
        engine = Mock()
        media = SimpleNamespace(metrics=None)
        engine.snapshot.return_value = dict(view=self.view)
        engine.record.return_value = dict(view=self.view, events=self.goal_window()+self.events)
        with TemporaryDirectory() as folder:
            out = Path(folder)
            self.assertFalse(publish(engine, out, media))
            (out/"quality-input.json").write_text(json.dumps(self.data), encoding="utf8")
            self.view["stop"] = "UNCONFIRMED"
            self.assertFalse(publish(engine, out, media))
            self.view["stop"] = "CONFIRMED"
            ref = dict(targets_m=self.data["targets_m"], required_stages=STAGES)
            path = out/"profile.json"
            path.write_text(json.dumps(dict(reference=dict(ref, targets_m=[]))), encoding="utf8")
            with patch("builtins.print") as log:
                self.assertTrue(publish(engine, out, media))
                log.assert_called_once_with("QUALITY_UNAVAILABLE", "ValueError", flush=True)
            engine.append_evaluation.assert_not_called()
            self.assertIsNone(media.metrics)
            path.write_text(json.dumps(dict(reference=ref)), encoding="utf8")
            self.assertTrue(publish(engine, out, media))
            engine.append_evaluation.assert_called_once()
            self.assertEqual(engine.append_evaluation.call_args.kwargs["quality"], "PASS")
            self.assertEqual(media.metrics[0], "task")

    def test_wrong_task_stop_and_stale_approval_rejected(self):
        for key, value in (("task_id","another"), ("stop_request_id","old"), ("rest_sim_s",.8)):
            old, self.data[key] = self.data[key], value
            with self.assertRaises(ValueError):
                self.bind()
            self.data[key] = old
        for key, value in (("state","FAILED"), ("stop","UNCONFIRMED"), ("source","replay"),
                           ("pending_stop",True), ("method","left-aperture/1")):
            old, self.view[key] = self.view[key], value
            with self.assertRaises(ValueError):
                self.bind()
            self.view[key] = old
        self.events.pop(1)
        with self.assertRaises(ValueError):
            self.bind()

    def test_private_metrics_do_not_cross_tasks(self):
        media = SimpleNamespace(metrics=("task", {"iou":.91}))
        def show():
            return with_camera(dict(view=self.view), media)["view"].get("fold_metrics")
        self.assertIsNone(show())
        self.view["result"].update(quality="PASS", quality_reason="SIMULATION_L01_L08")
        self.assertEqual(show(), {"iou":.91})
        self.view["task_id"] = "another"
        self.assertIsNone(show())
