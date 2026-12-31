"""Through-feed physics, review gating and media are independent of the desktop."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.simulation.a3 import conveyor
from tools.simulation.a3.live_media import TaskMedia


class ThroughFeed(unittest.TestCase):
    def test_same_direction_continuous_dock_and_material_motion(self):
        self.assertEqual(conveyor.pose(conveyor.END, False), conveyor.pose(0, True))
        for outgoing in (False, True):
            rows = []
            for i in range(conveyor.END+1):
                x, y, z = conveyor.pose(i, outgoing)
                rows.append(dict(step=i, sim_s=i/60, carrier_m=[x, y, z],
                                 landmarks_m=[[x, y, .02]]*8))
            self.assertAlmostEqual(conveyor.validate_stroke(rows, outgoing)["travel_m"],
                                   conveyor.DISTANCE)
            with self.assertRaisesRegex(ValueError, "CARRIER_CLOCK"):
                conveyor.validate_stroke(rows[:25]+[rows[24]]+rows[26:], outgoing)
            rows[-1]["landmarks_m"] = rows[0]["landmarks_m"]
            with self.assertRaisesRegex(ValueError, "CARRIER_DRIFT"):
                conveyor.validate_stroke(rows, outgoing)

    def test_loaded_outfeed_limits_peak_speed_without_delaying_delivery(self):
        rows = []
        for i in range(conveyor.END+1):
            x, y, z = conveyor.pose(i, True, steady=True)
            rows.append(dict(step=i, sim_s=i/60, carrier_m=[x, y, z], landmarks_m=[[x, y, .02]]*8))
        x = [r["carrier_m"][0] for r in rows]
        self.assertEqual(x[0], 0)
        self.assertAlmostEqual(x[-1], -conveyor.DISTANCE)
        speed = [60*(a-b) for a, b in zip(x, x[1:])]
        self.assertGreaterEqual(min(speed), 0.)
        self.assertAlmostEqual(max(speed), .4)
        self.assertAlmostEqual(max(abs(a-b) for a, b in zip(speed, speed[1:])), .01046, places=4)
        conveyor.validate_stroke(rows, True, steady=True)
        with self.assertRaisesRegex(ValueError, "CARRIER_PATH"):
            conveyor.validate_stroke(rows, True)
        rows[233]["landmarks_m"][1][0] += .0351
        with self.assertRaisesRegex(ValueError, "CARRIER_DRIFT"):
            conveyor.validate_stroke(rows, True, steady=True)

    def test_all_ten_pallets_advance_without_jumps_or_overlaps(self):
        from tools.simulation.a3.batch_line import slot_x
        pitch = conveyor.DISTANCE
        positions = [(i+1)*pitch for i in range(conveyor.BATCH_SIZE)]

        def move(active, x):
            next_positions = [slot_x(i, active, x) for i in range(len(positions))]
            for a, b in zip(next_positions, next_positions[1:]):
                self.assertAlmostEqual(b-a, pitch)
            for before, after in zip(positions, next_positions):
                self.assertLessEqual(after, before + 1e-9)
                self.assertLess(before-after, .012)
            positions[:] = next_positions

        for tick in range(conveyor.FAST_END+1):
            move(0, conveyor.pose(tick, False, fast=True)[0])
        for active in range(conveyor.BATCH_SIZE):
            self.assertAlmostEqual(positions[active], 0.)
            for tick in range(conveyor.END+1):
                move(active, conveyor.pose(tick, True, steady=True)[0])
                if active+1 < len(positions):
                    self.assertAlmostEqual(positions[active+1], conveyor.queued_pose(tick)[0])
            self.assertAlmostEqual(positions[active], -pitch)
        self.assertTrue(all(x < 0 for x in positions))

    def test_shared_arrival_and_docking_are_separate_continuous_strokes(self):
        def samples(pose, end):
            rows = []
            for tick in range(end+1):
                x, y, z = pose(tick)
                rows.append(dict(step=tick, sim_s=tick/60, carrier_m=[x, y, z], landmarks_m=[[x, y, .02]]*8))
            return rows

        shared = samples(conveyor.queued_pose, conveyor.END)
        dock = samples(conveyor.dock_pose, conveyor.VERTICAL+conveyor.SETTLE)
        self.assertEqual(shared[-1]["carrier_m"], dock[0]["carrier_m"])
        self.assertEqual(tuple(dock[-1]["carrier_m"]), conveyor.pose(0, True))
        self.assertAlmostEqual(conveyor.validate_stroke(shared, False, queued=True)["travel_m"],
                               conveyor.DISTANCE)
        self.assertEqual(conveyor.validate_stroke(dock, False, dock_only=True)["travel_m"], 0.)
        shared[110]["carrier_m"][0] += .002
        with self.assertRaisesRegex(ValueError, "CARRIER_PATH"):
            conveyor.validate_stroke(shared, False, queued=True)
        with self.assertRaisesRegex(ValueError, "CARRIER_LENGTH"):
            conveyor.validate_stroke(dock, False, fast=True)

    def test_live_dock_does_not_repeat_the_shared_segment_but_replay_contains_it(self):
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = "a"*32
            files = [root/"handoff/0000.jpg", root/"infeed/0000.jpg", root/task/"00000001-motion.jpg"]
            for path in files:
                path.parent.mkdir()
                path.write_bytes(b"image")
            media = TaskMedia(root, "encoder")
            self.assertEqual(media.arrival(""), ("in0", files[1]))
            self.assertIsNone(media.arrival("in0"))
            with patch.object(media, "_encode") as encode:
                _, count, moving = media.video(task)
            self.assertEqual((count, moving), (3, True))
            encode.assert_called_once_with(files, root/task/"replay.mp4")

    def test_arrival_is_local_to_this_trial_and_excludes_the_docked_preview(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"media"
            self.assertIsNone(TaskMedia(root, "").arrival(""))
            (root/"infeed").mkdir(parents=True)
            for name in ("0000", "0001"):
                (root/"infeed"/(name+".jpg")).write_bytes(name.encode())
            (root/"preview.jpg").write_bytes(b"docked")
            media = TaskMedia(root, "")
            self.assertEqual(media.arrival("")[0], "in0")
            self.assertEqual(media.arrival("in0")[0], "in1")
            self.assertIsNone(media.arrival("in1"))
            self.assertIsNone(media.arrival("0"))
            self.assertEqual(media.latest(None)[0], 0)

    def test_delivery_requires_pass_confirmed_rest_and_same_task(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"media"
            (root/"infeed").mkdir(parents=True)
            (root/"infeed/0000.jpg").touch()
            media = TaskMedia(root, "")
            task = "a"*32
            view = dict(state="COMPLETED", stop="CONFIRMED", task_id=task,
                        result=dict(quality="PASS"))
            self.assertEqual(media.transfer(view), "WAITING")
            media.release = task
            self.assertEqual(media.transfer(view), "OUTFEED")
            arrived = root.parent/"released"
            arrived.write_text("b"*32)
            self.assertEqual(media.transfer(view), "OUTFEED")
            arrived.write_text(task)
            self.assertEqual(media.transfer(view), "DELIVERED")
            for update in (dict(stop="UNCONFIRMED"), dict(pending_stop=True),
                           dict(state="TERMINATED"), dict(result=dict(quality="FAIL")),
                           dict(result=dict(quality="NOT_ASSESSED"))):
                self.assertIsNone(media.transfer({**view, **update}))
            self.assertEqual(media.transfer(dict(view, task_id="b"*32)), "WAITING")

    def test_failed_delivery_and_timed_out_review_do_not_block_inspection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"media"
            (root/"infeed").mkdir(parents=True)
            (root/"infeed/0000.jpg").touch()
            media = TaskMedia(root, "")
            task = "f"*32
            v = dict(state="COMPLETED", stop="CONFIRMED", task_id=task,
                     result=dict(quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
            self.assertEqual(media.transfer(v), "INSPECTING")
            media.review_done = True
            self.assertIsNone(media.transfer(v))
            media.release = task
            v["result"] = dict(quality="PASS")
            failure = root.parent/"delivery-failed"
            failure.write_text("e"*32)
            self.assertEqual(media.transfer(v), "OUTFEED")
            failure.write_text(task)
            self.assertEqual(media.transfer(v), "BLOCKED")
            (root.parent/"released").write_text(task)
            self.assertEqual(media.transfer(v), "BLOCKED")

    def test_faster_conveyor_keeps_distance_and_settling(self):
        self.assertLess(conveyor.FAST_END, conveyor.END)
        self.assertEqual(conveyor.FAST_END % conveyor.STRIDE, 0)
        for outgoing in (True, False):
            rows = []
            for i in range(conveyor.FAST_END+1):
                p = conveyor.pose(i, outgoing, fast=True)
                rows.append(dict(step=i, sim_s=i/60, carrier_m=p, landmarks_m=[p]*8))
            proof = conveyor.validate_stroke(rows, outgoing, fast=True)
            self.assertAlmostEqual(proof["travel_m"], conveyor.DISTANCE)
            self.assertEqual(proof["last_12_span_m"], 0.)
            with self.assertRaisesRegex(ValueError, "CARRIER_LENGTH"):
                conveyor.validate_stroke(rows, outgoing)

    def test_retiming_respects_joint_speed_and_endpoint(self):
        import numpy as np
        from tools.simulation.a3.fold_motion import check_path, faster_path
        start = np.zeros((2, 30), dtype=np.float32)
        rows = np.repeat(start[None], 60, axis=0)
        rows[:, 0, 1] = np.cumsum([.04]*15 + [.015]*45)
        rows[:, 1, 4] = np.cumsum([.012]*45 + [.04]*15)
        fast = faster_path(start, rows)
        self.assertLess(len(fast), len(rows))
        self.assertTrue(np.array_equal(fast[-1], rows[-1]))
        check_path(start, fast, np.tile([-2., 2.], (2, 30, 1)))
