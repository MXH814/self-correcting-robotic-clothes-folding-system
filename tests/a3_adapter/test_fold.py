"""Small contract tests. No SDK, renderer, GPU, or human approval is simulated."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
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
from tools.simulation.a3.landmarks import reference_from_initial
from tools.simulation.a3.live_media import FoldMeasurements
from tools.simulation.a3.review_fold import check_motion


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

    def test_no_recovery_or_completion_without_actual_commands(self):
        row = dict(case="B", commands=0, steps=0, recovery_commands=1, local_recovery="HELD",
                   state="COMPLETED", quality="PASS", moves=[])
        for wrong in (row, dict(row, commands=1), dict(row, recovery_commands=0),
                      dict(row, steps=30, commands=1, recovery_commands=2)):
            with self.assertRaises(ValueError):
                check_motion(wrong)

    def test_detector_checks_all_holds(self):
        for stage in fold.STAGES:
            monitor = Monitor(fold.fold_detector())
            for i, (raw, status) in enumerate(((.2, "NORMAL"), (.19, "ANOMALY"), (float("nan"), "UNKNOWN"))):
                self.assertEqual(monitor.observe_score("t", 1, stage+"_HOLD", str(i), i*.1, raw).status, status)

    def test_equivalent_detector_cannot_change_policy_or_register_itself(self):
        detector = fold.fold_detector()
        caps = fold.capabilities("local")
        policy = validate_simulation(detector, caps, capability_id(caps), sleeve.PROFILE)
        alternate = replace(detector, method="equivalent-contact/2", score=lambda _, features: features[0])
        for sensor in (detector, alternate):
            self.check_missing_sensor(sensor, policy)
            adapter = Mock()
            rt = Runtime(adapter, caps, sleeve.PROFILE, sensor, FakeClock(), Mock(), Mock(),
                         "simulation", 0, policy=policy)
            rt.t = Task(task_id="task", state="RUNNING")
            rt.halt = None
            rt.inflight = dict(command_id="move")
            rt.feedback(dict(event="REJECTED", schema_version=caps["schema_version"], source="simulation",
                             device_session="local", command_id="move", sequence_no=1, task_id="task",
                             control_generation=rt.generation, device_sim_s=1., reason_code="DISPATCH_EXPIRED"))
            self.assertEqual((rt.t.state, rt.t.reason), ("FAILED", "DISPATCH_EXPIRED"))
            self.assertEqual(adapter.send.call_args.args[0]["operation"], "HALT")
            self.assertEqual(rt.view()["task_scope"], "whole_garment")
            self.assertEqual(rt.allowed(), [])
        # Runtime semantics are portable. Production assembly still refuses unapproved replacements.
        for changed in (caps, dict(caps, adapter_version="unknown"), dict(caps, task_scope="whole_garment")):
            with self.assertRaises(ValueError):
                validate_simulation(alternate, changed, capability_id(changed), sleeve.PROFILE)

    def check_missing_sensor(self, sensor, policy):
        clock = FakeClock()
        clock.now = 1.
        adapter, worker = Mock(), Mock()
        caps = fold.capabilities("local")
        runtime = Runtime(adapter, caps, sleeve.PROFILE, sensor, clock, worker, Mock(),
                          "simulation", 0, policy=policy)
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
        self.assertEqual(runtime.t.reason, "GRASP_SENSOR_UNAVAILABLE")
        self.assertEqual(runtime.t.state, "WAITING_ASSISTANCE")
        worker.submit.assert_not_called()
        self.assertEqual([call.args[0]["operation"] for call in adapter.send.call_args_list], ["HALT", "HALT"])
        runtime.t.state, runtime.halt, runtime.stop = "TERMINATED", None, "CONFIRMED"
        self.assertFalse(runtime.allowed())


class Review(unittest.TestCase):
    def setUp(self):
        self.ref = reference_from_initial([[-.18, 1., .02], [.18, 1., .02], [-.18, .5, .02],
                [.18, .5, .02], [0., 1., .02], [0., .5, .02], [-.47, .6, .02], [.47, .6, .02]])
        targets = self.ref["targets_m"]
        self.data = dict(task_id="task", stop_request_id="stop", rest_sim_s=1.,
                         **deepcopy(self.ref), physical_anomaly=False,
                         completed_stages=STAGES.copy(),
                         hem_skew_mm=0., thickness_mm=10.,
                         samples=[dict(sim_s=1+(i*5+1)/60, positions_m=deepcopy(targets)) for i in range(25)])
        self.view = dict(state="COMPLETED", task_id="task", stop="CONFIRMED", pending_stop=False,
                         source="simulation", method="pad-contact/1",
                         result=dict(quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
        self.events = [dict(event="SEGMENT_FINISHED", details=dict(stage=s, stage_complete=True))
                       for s in fold.STAGES]
        self.events.append(dict(event="REST_CONFIRMED", task_id="task", state="COMPLETED", details=dict(
            evidence=dict(stop_request_id="stop", task_id="task", device_sim_s=1.))))

    def bind(self):
        return bind_evaluation(json.dumps(self.data).encode(), dict(view=self.view, events=self.events), self.ref)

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

    def check_publication(self, ref, expected, data=None, reason=None):
        engine = Mock()
        media = SimpleNamespace(metrics=None)
        engine.snapshot.return_value = dict(view=self.view)
        engine.record.return_value = dict(view=self.view, events=self.goal_window()+self.events)
        with TemporaryDirectory() as folder:
            out = Path(folder)
            self.assertFalse(publish(engine, out, media))
            (out/"quality-input.json").write_text(json.dumps(data or self.data), encoding="utf8")
            self.view["stop"] = "UNCONFIRMED"
            self.assertFalse(publish(engine, out, media))
            self.view["stop"] = "CONFIRMED"
            (out/"profile.json").write_text(json.dumps(dict(reference=ref)), encoding="utf8")
            with patch("builtins.print"):
                self.assertTrue(publish(engine, out, media))
            engine.append_evaluation.assert_called_once()
            result = engine.append_evaluation.call_args.kwargs
            self.assertEqual(result["quality"], expected)
            self.assertEqual(result["reason"], reason or "SIMULATION_L01_L08")
            if expected == "NOT_ASSESSED":
                self.assertIsNone(media.metrics)
                self.assertFalse((out/"quality.json").exists())
            else:
                self.assertEqual(media.metrics.task, "task")
                self.assertEqual(media.metrics.evidence, result["evidence_ref"])
                self.assertEqual(json.loads((out/"quality.json").read_bytes())["quality"], expected)

    def test_every_reference_field_must_be_present(self):
        self.check_publication(self.ref, "PASS")
        for key in self.ref:
            with self.subTest(missing=key):
                partial = deepcopy(self.ref)
                del partial[key]
                self.check_publication(partial, "NOT_ASSESSED", reason="REFERENCE_MISSING_"+key.upper())
                incomplete = deepcopy(self.data)
                del incomplete[key]
                self.check_publication(self.ref, "NOT_ASSESSED", incomplete, "REFERENCE_MISSING_"+key.upper())

    def test_frozen_reference_shapes_finiteness_and_material_identity(self):
        for key, value, reason in (
                ("targets_m", [[1., 2.]] * 8, "TARGETS_M"), ("initial_m", [[1., 2., 3.]] * 7, "INITIAL_M"),
                ("initial_m", [[1., 2., float("inf")]] * 8, "INITIAL_M"),
                ("targets_m", [[True, .1, .1]] * 8, "TARGETS_M"),
                ("patches", self.ref["patches"][::-1], "PATCHES"),
                ("patches", [[0] * 6] * 8, "PATCHES"),
                ("shoulder_m", float("nan"), "SHOULDER_M"), ("hem_m", -.1, "HEM_M"),
                ("hem_m", .345, "HEM_M"), ("required_stages", STAGES[::-1], "STAGES")):
            with self.subTest(key=key, reason=reason):
                self.check_publication(dict(self.ref, **{key:value}), "NOT_ASSESSED",
                                       dict(self.data, **{key:value}), "REFERENCE_INVALID_"+reason)

    def test_four_control_groups_and_corresponding_target_replacement(self):
        # Reference, observed displacement, co-shifted target, missing frozen target.
        self.check_publication(self.ref, "PASS")
        for row in self.data["samples"]:
            row["positions_m"][6][0] += .20
        self.check_publication(self.ref, "FAIL")
        self.data["targets_m"][6][0] += .20
        self.check_publication(self.ref, "NOT_ASSESSED", reason="REFERENCE_INVALID_TARGETS_M")
        incomplete = deepcopy(self.ref)
        del incomplete["targets_m"]
        self.check_publication(incomplete, "NOT_ASSESSED", reason="REFERENCE_MISSING_TARGETS_M")
        self.check_publication(dict(self.ref, targets_m=self.data["targets_m"]), "NOT_ASSESSED",
                               reason="REFERENCE_INVALID_TARGETS_M")

    def test_even_a_self_consistent_but_replaced_start_is_not_the_profile(self):
        other = deepcopy(self.ref["initial_m"])
        other[7][2] += .001
        self.check_publication(self.ref, "NOT_ASSESSED", dict(self.data, **reference_from_initial(other)),
                               "REFERENCE_CHANGED_INITIAL_M")

    def test_legacy_review_matches_known_vectors(self):
        root = Path(__file__).resolve().parents[2] / "docs/assignment-3/evidence"
        # This optional comparison is offline only, and cannot load an unpinned program.
        old = root/"hu/review.py"
        if not old.exists():
            self.skipTest("legacy archive absent")
        expected = json.loads((root/"zhang/whole-1218/results.json").read_bytes())["review_sha256"]
        self.assertEqual(sha256(old.read_bytes().replace(b"\r\n", b"\n")).hexdigest(), expected)
        quality = runpy.run_path(str(old))["quality"]
        for vector in sorted((root/"zhang/whole-1218").rglob("*.json")):
            if vector.name == "results.json":
                continue
            data = json.loads(vector.read_bytes())
            self.assertEqual(assess(data), quality(data))
        for offset in (.08, .16, .3):
            self.data["samples"][-1]["positions_m"][6][0] += offset
            self.assertEqual(assess(self.data), quality(self.data))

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

    def test_sampling_requires_active_supervisor_and_current_task(self):
        from time import perf_counter
        from tools.simulation.a3.fold_quality import collection_status
        engine, media = Mock(), SimpleNamespace(metrics=None)
        engine.snapshot.return_value = dict(view=self.view)
        engine.record.return_value = dict(view=self.view, events=self.events)
        packet = dict(view=self.view)
        def sampling():
            return with_camera(packet, media, read_record=Mock())["view"].get("fold_sampling", False)
        with TemporaryDirectory() as folder:
            marker = Path(folder)/"sampling.json"
            for task, stop in (("other", "stop"), ("task", "wrong"), ("task", "stop")):
                marker.write_text(json.dumps(dict(task_id=task, stop_request_id=stop,
                                  rest_sim_s=1., wall_s=perf_counter())), encoding="utf8")
                collection_status(engine, {}, marker.parent, media)
                self.assertEqual(sampling(), task == "task" and stop == "stop")
            self.assertNotIn("fold_sampling", with_camera(packet, media)["view"])
            self.assertNotIn("fold_sampling", with_camera(dict(packet, read_only=True), media,
                                                          read_record=Mock())["view"])
            media.collecting = ("task", perf_counter()-1)
            self.assertFalse(sampling())

    def test_private_metrics_match_last_review_and_last_stop(self):
        metrics = FoldMeasurements("task", "stop", "evidence", "PASS", {"iou":.91})
        media = SimpleNamespace(metrics=metrics)
        def show():
            return with_camera(dict(view=self.view, events=self.events), media)["view"].get("fold_metrics")
        self.assertIsNone(show())
        self.view["result"].update(quality="PASS", quality_reason="SIMULATION_L01_L08")
        self.assertIsNone(show())
        self.events.append(dict(event="EVALUATION", task_id="task", details=dict(
            quality="PASS", reason="SIMULATION_L01_L08", evidence_ref="evidence")))
        self.assertEqual(show(), {"iou":.91})
        for key in ("task", "stop", "evidence", "quality"):
            media.metrics = metrics._replace(**{key: "another"})
            self.assertIsNone(show())
        media.metrics = metrics
        self.events.append(deepcopy(self.events[-2]))
        self.assertIsNone(show())


class MatchedTrials(unittest.TestCase):
    def pair(self, case):
        from tools.simulation.a3.compare_fold import fingerprint
        root = Path(__file__).resolve().parents[2]/"docs/assignment-3/evidence/zhang/final-f7de19c"
        inputs = [json.loads((root/r/(case+".json")).read_bytes()) for r in ("fold-check", "repeat")]
        records = [dict(case=case, trial=i, task=d["task_id"], config=dict(seed=17), state="COMPLETED",
                        stop="CONFIRMED", eligible=False, result=dict(quality=assess(d)["quality"]),
                        input_sha256=fingerprint(d)) for i,d in enumerate(inputs)]
        return records, inputs

    def test_frozen_pairs_exceed_tolerance_even_when_both_grades_pass(self):
        from tools.simulation.a3.compare_fold import compare
        for case, i, delta in (("A", 2, .0179818653), ("B", 6, .0874027190)):
            result = compare(case, *self.pair(case))
            self.assertEqual(result["verdict"], "FAIL")
            self.assertAlmostEqual(result["landmarks"][i]["delta"], delta)
            self.assertFalse(result["landmarks"][i]["within"])
            self.assertEqual(bool(result["label_changes"]), case == "B")

    def test_seed_identity_and_label_checks_are_independent(self):
        from tools.simulation.a3.compare_fold import compare, fingerprint
        rows, inputs = self.pair("A")
        inputs[1] = dict(inputs[0], task_id=rows[1]["task"])
        rows[1]["input_sha256"] = fingerprint(inputs[1])
        self.assertEqual(compare("A", rows, inputs)["verdict"], "PASS")
        rows[1]["result"]["help_requested"] = True
        self.assertEqual(compare("A", rows, inputs)["verdict"], "FAIL")
        rows[1]["config"]["seed"] = 18
        self.assertEqual(compare("A", rows, inputs)["verdict"], "NOT_COMPARABLE")
        rows[1]["trial"] = rows[0]["trial"]
        with self.assertRaises(ValueError):
            compare("A", rows, inputs)
