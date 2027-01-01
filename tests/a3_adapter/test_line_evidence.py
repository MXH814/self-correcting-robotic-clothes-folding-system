"""The downstream receipt must refer to the actual final stop and sample."""
import json
from math import fsum, nextafter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.simulation.a3 import conveyor
from tools.simulation.a3.verify_fold import FinalSample, same_score, verify_transfer
from tools.simulation.a3.verify_studio import verify_handoff


class TestRecordedMeans(unittest.TestCase):
    def test_two_python_sums_but_no_general_float_tolerance(self):
        errors = [.0625] + [2.**-58]*7
        data = dict(targets_m=[[0.]*3]*8, samples=[dict(positions_m=[[x, 0., 0.] for x in errors])])
        old = dict(quality="PASS", w0_m=1., worst=dict(mean=.0625/8, peak=.0625))
        new = dict(old, worst=dict(old["worst"], mean=fsum(errors)/8))
        self.assertNotEqual(old, new)
        self.assertTrue(same_score(data, old, new))
        self.assertTrue(same_score(data, new, old))
        self.assertFalse(same_score(data, old, dict(new, quality="FAIL")))
        for key in ("mean", "peak"):
            changed = dict(new["worst"])
            changed[key] = nextafter(changed[key], 1.)
            self.assertFalse(same_score(data, old, dict(new, worst=changed)))


class TestReleaseEvidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = "b"*32
        self.view = dict(state="COMPLETED", task_id=self.task, stop="CONFIRMED", pending_stop=False,
                         result=dict(quality="PASS"))
        self.profile = dict(trial_id="trial", reference=dict(initial_m=[[0., .8, 0.]]*8))
        self.item = None
        self.final = FinalSample(self.task, "actual-stop", 30., 32.)
        (self.root/"media/infeed").mkdir(parents=True)
        self.frames = []
        for index in range(conveyor.END//conveyor.STRIDE+1):
            (self.root/f"media/infeed/{index:04d}.jpg").write_bytes(b"frame")
            self.frames.append(self.root/f"{index:08d}-outfeed.jpg")
        endpoint = np.zeros((1, 9844, 3))
        endpoint[:, :, 1] = .8
        np.save(self.root/"endpoint.npy", endpoint)
        (self.root/"released").write_text(self.task, encoding="ascii")
        self.save("infeed", self.stroke(False, 0.))

    @staticmethod
    def stroke(outgoing, start, *, fast=False, steady=False, mesh="mesh"):
        rows = []
        for i in range((conveyor.FAST_END if fast else conveyor.END)+1):
            x, y, z = conveyor.pose(i, outgoing, fast=fast, steady=steady)
            tick = int(start*60)+i
            rows.append(dict(step=tick, sim_s=tick/60, carrier_m=[x, y, z],
                             landmarks_m=[[x, y, 0.]]*8, frame=i//conveyor.STRIDE))
        return dict(trial="trial", mesh=mesh, rows=rows)

    def save(self, name, obj):
        (self.root/(name+".json")).write_text(json.dumps(obj), encoding="utf8")

    def verify(self, *, stop="actual-stop", start=32., mesh="mesh", expected_handoff=None):
        # These three files always agree, even when they all name the wrong stop.
        self.save("sampling", dict(task_id=self.task, stop_request_id=stop, rest_sim_s=self.final.rest_sim_s))
        self.save("release", dict(task=self.task, stop=stop))
        out = self.stroke(True, start, steady=self.profile.get("steady_outfeed", False), mesh=mesh)
        if getattr(self, "slip", 0):
            x, y, z = out["rows"][-1]["landmarks_m"][0]
            out["rows"][-1]["landmarks_m"][0] = [x+self.slip, y, z]
        self.save("outfeed", dict(out, task=self.task, stop=stop))
        return verify_transfer(self.root, self.profile, self.task, self.view, self.frames, True,
                               final=self.final, batch_item=self.item, expected_handoff=expected_handoff)

    def test_stationary_tick_at_last_sample_or_later(self):
        for start in (32., 33.):
            proof = self.verify(start=start)
            self.assertAlmostEqual(proof["outfeed"]["travel_m"], conveyor.DISTANCE)

    def test_matching_markers_do_not_replace_the_verified_stop(self):
        with self.assertRaisesRegex(ValueError, "release identity"):
            self.verify(stop="another-stop")

    def test_early_departure_despite_matching_landmarks(self):
        with self.assertRaisesRegex(ValueError, "departure before final sample"):
            self.verify(start=10.)

    def test_cannot_reuse_another_tasks_final_sample(self):
        self.final = self.final._replace(task="c"*32)
        with self.assertRaisesRegex(ValueError, "release identity"):
            self.verify()

    def batch(self):
        self.item = dict(piece=1, mesh="/World/Garment01")
        self.profile.update(self.item, batch_size=10, fast_line=True, fast_outfeed=False, steady_outfeed=True)
        for photo in (self.root/"media/infeed").glob("*.jpg"):
            if int(photo.stem) > conveyor.FAST_END//conveyor.STRIDE:
                photo.unlink()
        self.save("infeed", self.stroke(False, 0., fast=True, mesh=self.item["mesh"]))

    def shared_arrival(self):
        self.batch()
        self.item["piece"] = 3
        self.profile.update(piece=3, coupled=True, dock_only=True, previous_step=5188)
        self.final = FinalSample(self.task, "actual-stop", 100., 102.)
        (self.root/"media/handoff").mkdir()
        shared = []
        for i in range(conveyor.END+1):
            tick = 5188-conveyor.END+i
            x, y, z = conveyor.queued_pose(i)
            shared.append(dict(step=tick, sim_s=tick/60, carrier_m=[x, y, z],
                               landmarks_m=[[x, y, 0.]]*8))
            if i % conveyor.STRIDE == 0:
                (self.root/f"media/handoff/{i//conveyor.STRIDE:04d}.jpg").write_bytes(b"frame")
        self.save("handoff", dict(self.item, trial="trial", rows=shared))
        gap = dict(reason="garment changed between handoff and docking", limit_mm=3,
                   maximum_mm=5.423, landmark=4, axis="X", shared_end=5188, dock_start=5494)
        dock = []
        for i in range(conveyor.VERTICAL+conveyor.SETTLE+1):
            points = [[0., .8, 0.]]*8
            points[3] = [gap["maximum_mm"]/1000, .8, 0.]
            dock.append(dict(step=5494+i, sim_s=(5494+i)/60, carrier_m=conveyor.dock_pose(i),
                             landmarks_m=points, frame=i//conveyor.STRIDE))
        self.profile["reference"]["initial_m"] = dock[-1]["landmarks_m"]
        for photo in (self.root/"media/infeed").glob("*.jpg"):
            if int(photo.stem) > (len(dock)-1)//conveyor.STRIDE:
                photo.unlink()
        self.save("infeed", dict(mesh=self.item["mesh"], trial="trial", rows=dock))
        return gap

    def test_registered_handoff_still_checks_frames_and_delivery(self):
        gap = self.shared_arrival()
        with self.assertRaisesRegex(ValueError, "garment changed"):
            self.verify(start=102., mesh=self.item["mesh"])
        proof = self.verify(start=102., mesh=self.item["mesh"], expected_handoff=gap)
        self.assertEqual(proof["handoff_failure"], gap)
        self.assertEqual(proof["intro_frames"], len(self.frames)+(conveyor.VERTICAL+conveyor.SETTLE)//conveyor.STRIDE+1)
        self.assertAlmostEqual(proof["outfeed"]["max_slip_m"], 0.)
        (self.root/"media/handoff/0005.jpg").unlink()
        with self.assertRaisesRegex(ValueError, "shared frames"):
            self.verify(start=102., mesh=self.item["mesh"], expected_handoff=gap)

    def test_registered_handoff_must_match_measured_failure(self):
        gap = self.shared_arrival()
        for key, value in (("axis", "Y"), ("landmark", 5), ("maximum_mm", 5.42),
                           ("limit_mm", 6), ("shared_end", 5187), ("dock_start", 5495)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "handoff evidence"):
                self.verify(start=102., mesh=self.item["mesh"], expected_handoff={**gap, key: value})

    def check_experiment_item(self, gap, slip="0", frames=None):
        # Isolate device and ledger reconstruction, retaining the actual transport
        # validator, per-item CSV comparison and archive comparison.
        from tools.simulation.a3 import verify_seed30 as experiment

        metrics = dict(worst=dict(sleeve=.04), iou=.93)
        self.save("device", {})
        intro = (conveyor.VERTICAL+conveyor.SETTLE)//conveyor.STRIDE+1
        expected = (intro+len(self.frames) if gap else conveyor.FAST_END//conveyor.STRIDE+1)
        if frames is None:
            frames = expected+len(self.frames)+20
        row = {"总序号": "53", "送达": "是", "质检": "PASS", "录像SHA256": "video",
               "录像帧数": frames, "出料最大滑移_mm": slip, "最大袖口偏差_%": 4, "轮廓重合度_%": 93}
        ledger = dict(task=self.task, view=self.view)

        def execute(folder, profile, ledger, device, *, batch_item, expect_drift, expected_handoff):
            transfer = self.verify(start=102., mesh=batch_item["mesh"], expected_handoff=expected_handoff)
            return dict(metrics=metrics, video_sha256="video", frames=transfer["intro_frames"]+len(self.frames),
                        transfer=transfer), self.frames, self.final

        with patch.object(experiment, "verify_execution", execute):
            return experiment.check_item(self.root, self.profile, ledger, self.item, row, gap)

    def test_registered_handoff_does_not_hide_conflicting_receipts(self):
        gap = self.shared_arrival()
        self.save("item", dict(
            row=dict(task_id=self.task, piece=3, quality="PASS", outcome="COMPLETED", transfer="DELIVERED"),
            record=dict(read_only=True, view=dict(self.view, transfer="DELIVERED",
                                                 fold_metrics=dict(worst=dict(sleeve=.04), iou=.93)))))
        with patch("builtins.print") as report:
            self.assertTrue(self.check_experiment_item(gap))
            report.assert_called_once_with("FAIL handoff #53: 5.423 mm > 3 mm")
        (self.root/"delivery-failed").write_text(self.task, encoding="ascii")
        with self.assertRaisesRegex(ValueError, "release identity"):
            self.check_experiment_item(gap)

    def test_registered_handoff_keeps_recomputed_metrics_and_frame_count(self):
        gap = self.shared_arrival()
        self.save("item", dict(
            row=dict(task_id=self.task, piece=3, quality="PASS", outcome="COMPLETED", transfer="DELIVERED"),
            record=dict(read_only=True, view=dict(self.view, transfer="DELIVERED",
                                                 fold_metrics=dict(worst=dict(sleeve=.03), iou=.93)))))
        with patch("builtins.print"):
            with self.assertRaisesRegex(ValueError, "archived task or measurement mismatch"):
                self.check_experiment_item(gap)
            with self.assertRaisesRegex(ValueError, "replay"):
                self.check_experiment_item(gap, frames=95)

    def test_delivered_slip_must_match_csv_even_below_limit(self):
        self.batch()
        self.final = FinalSample(self.task, "actual-stop", 100., 102.)
        self.slip = .03043241
        with self.assertRaisesRegex(ValueError, "outfeed slip"):
            self.check_experiment_item(None, slip="0")

    def test_batch_requires_the_manifest_profile_and_both_strokes(self):
        self.batch()
        first, other = self.item["mesh"], "/World/Garment02"
        self.assertIn("outfeed", self.verify(mesh=first))
        with self.assertRaisesRegex(ValueError, "release identity"):
            self.verify(mesh=other)
        self.profile["mesh"] = other
        with self.assertRaisesRegex(ValueError, "batch mesh"):
            self.verify(mesh=first)
        self.profile["mesh"] = first
        self.item["mesh"] = other
        with self.assertRaisesRegex(ValueError, "batch mesh"):
            self.verify(mesh=first)
        self.item = None
        with self.assertRaisesRegex(ValueError, "batch mesh"):
            self.verify(mesh=first)

    def test_unreleased_batch_still_checks_inbound_mesh(self):
        self.batch()
        self.view["result"]["quality"] = "NOT_ASSESSED"
        (self.root/"released").unlink()

        def inspect():
            return verify_transfer(self.root, self.profile, self.task, self.view, [], [], batch_item=self.item)

        self.assertNotIn("outfeed", inspect())
        self.save("infeed", self.stroke(False, 0., fast=True, mesh="/World/Garment02"))
        with self.assertRaisesRegex(ValueError, "batch mesh"):
            inspect()
        self.profile.pop("mesh")
        with self.assertRaisesRegex(ValueError, "batch mesh"):
            inspect()


class TestSharedHandoff(unittest.TestCase):
    def test_cross_check_pair_clock_pitch_mesh_and_shared_images(self):
        with TemporaryDirectory() as tmp:
            previous, current = Path(tmp)/"first", Path(tmp)/"second"
            (previous/"media/id1").mkdir(parents=True)
            (current/"media/handoff").mkdir(parents=True)
            prior = dict(piece=1, task_id="id1", trial_id="trial1", mesh="mesh1")
            incoming, sent = [], []
            for tick in range(conveyor.END+1):
                pair = dict(step=tick, sim_s=tick/60)
                if tick % conveyor.STRIDE == 0:
                    frame = tick//conveyor.STRIDE
                    pair["frame"] = frame
                    (previous/f"media/id1/{frame:08d}-outfeed.jpg").write_bytes(bytes([frame]))
                    (current/f"media/handoff/{frame:04d}.jpg").write_bytes(bytes([frame]))
                incoming.append(dict(pair, carrier_m=conveyor.queued_pose(tick)))
                sent.append(dict(pair, carrier_m=conveyor.pose(tick, True, steady=True)))
            (previous/"outfeed.json").write_text(json.dumps(dict(rows=sent)), encoding="utf8")
            shared = dict(prior_task="id1", prior_trial="trial1", piece=2, mesh="mesh2", rows=incoming)

            def verify():
                row = dict(handoff={}, sha256={})
                (current/"handoff.json").write_text(json.dumps(shared), encoding="utf8")
                verify_handoff(previous, current, prior, row)
                return row["handoff"]

            self.assertEqual(verify()["shared_steps"], conveyor.END+1)
            for target, changes in [(shared, dict(mesh="mesh1")), (shared, dict(prior_task="foreign")),
                                    (incoming[44], dict(step=43)), (incoming[44], dict(carrier_m=[0, 0, 0]))]:
                original = target.copy()
                target.update(changes)
                with self.assertRaises(ValueError):
                    verify()
                target.update(original)
            (current/"media/handoff/0005.jpg").write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "different handoff exposure"):
                verify()
