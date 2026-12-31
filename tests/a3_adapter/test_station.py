"""Validate workstation camera evidence without starting a browser or Isaac."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from tools.simulation.a3.verify_fold import verify_gap


class InterruptedCamera(unittest.TestCase):
    def test_only_real_matching_camera_frames_allow_a_frozen_interval(self):
        task = "a"*32
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)/"A"
            folder.mkdir()
            camera = folder/"frame.jpg"
            camera.write_bytes(b"sample")
            frames = [camera]*3
            start = dict(task=task, id=task, state="RUNNING", frame=1, visible=True,
                         controls=True, otherVideo=False, live=True, at=700, text="实时", sha256="a"*64)
            during = dict(start, live=False, at=2300, text="画面暂未更新")
            end = dict(start, frame=3, at=2500, sha256="b"*64)
            gap = dict(task=task, before=start, frozen=during, after=end, intents=1,
                       dropped=[dict(task=task, frame=2, sha256=sha256(camera.read_bytes()).hexdigest())])
            gap["dropped"].append(deepcopy(gap["dropped"][0]))
            result = verify_gap(folder, task, gap, frames)
            self.assertEqual((result["resumed_frame"], result["withheld"], result["unique_frames"]), (3, 2, 1))
            for k, value in (("task", "wrong"), ("frame", 1), ("frame", 4), ("frame", 2.0)):
                bad = deepcopy(gap)
                bad["dropped"][0][k] = value
                with self.subTest(dropped=k, value=value), self.assertRaises(ValueError):
                    verify_gap(folder, task, bad, frames)
            for k, value in (("live", True), ("frame", 2), ("id", "x"), ("otherVideo", True),
                             ("sha256", "b"*64), ("text",""), ("controls",False), ("visible",False)):
                bad = deepcopy(gap)
                bad["frozen"][k] = value
                with self.subTest(key=k), self.assertRaises(ValueError):
                    verify_gap(folder, task, bad, frames)
            camera.write_bytes(b"different run")
            with self.assertRaises(ValueError):
                verify_gap(folder, task, gap, frames)


class WorkstationHistory(unittest.TestCase):
    def trace(self):
        return dict(preview=dict(visible=True, prepared=True, task="preview", frame="0",
                                 at=100, label="640 × 480"),
                    phases=[dict(task="a", state="RUNNING", stage=k)
                            for k in ("LEFT", "RIGHT", "FINISH")],
                    frames=[[200, "采集帧 1", "RUNNING", True]],
                    clicks=[["START", 100], ["inspect", 400], ["saveVideo", 500], ["live", 600]])

    def test_regrasp_can_repeat_left_but_running_stages_cannot_go_back(self):
        from tools.simulation.a3.station_receipt import check_trace

        trace = self.trace()
        left, right, finish = trace["phases"]
        trace["phases"] = [left, dict(left, state="RECOVERING"), left, right, right, finish, finish]
        check_trace(trace, "B", "a", True)
        for phases in ([left, right, left, finish], [left, right, finish, right]):
            trace["phases"] = phases
            with self.subTest(phases=phases), self.assertRaisesRegex(ValueError, "phase order"):
                check_trace(trace, "A", "a", False)

    def test_trace_requires_same_task_and_an_observed_review_before_returning(self):
        from tools.simulation.a3.station_receipt import check_trace

        trace = self.trace()
        check_trace(trace, "A", "a", True)
        for key, value in (("phases", list(reversed(trace["phases"]))),
                           ("frames", [[200, "采集帧 1", "RUNNING", False]]),
                           ("clicks", trace["clicks"][:-1]),
                           ("clicks", trace["clicks"][:2]+[["live", 450], ["saveVideo", 500]]),
                           ("preview", dict(trace["preview"], prepared=False))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_trace(dict(trace, **{key: value}), "B", "a", True)
        with self.assertRaises(ValueError):
            check_trace(trace, "B", "b", False)
        with self.assertRaises(ValueError):
            check_trace(trace, "C", "a", True)
        trace["clicks"].insert(1, ["TERMINATE", 300])
        trace["phases"] = [dict(task="a", state="WAITING_ASSISTANCE", stage="LEFT")]
        check_trace(trace, "C", "a", True)
