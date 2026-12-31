"""A closed quality review must not strand the online task or its replay."""
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import Mock, patch

from a3.core.guards import SCHEMA
from tools.simulation.a3.live_media import TaskMedia
from tools.simulation.a3.studio_http import Studio, StudioHandler


class StudioReview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        s = self.s = Studio(0)
        self.addCleanup(s.server_close)
        self.addCleanup(s.finish)
        s.RequestHandlerClass = StudioHandler
        s.phase, s.piece, s.feeding, s.source = "active", 1, True, "simulation"
        s.path, s.fingerprint = Path(tmp.name), "digest"
        self.task = "a"*32
        root = s.path/"media"
        (root/"infeed").mkdir(parents=True)
        (root/"infeed/0000.jpg").write_bytes(b"tray")
        (root/self.task).mkdir()
        (root/self.task/"00000001-motion.jpg").write_bytes(b"movement")
        (root/self.task/"replay.mp4").write_bytes(b"same-task")
        s.media = TaskMedia(root, "")
        self.v = dict(schema_version=SCHEMA, source="simulation", task_scope="whole_garment",
                      task_id=self.task, state="COMPLETED", stop="CONFIRMED", pending_stop=False,
                      result=dict(quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
        self.s.engine = Mock()
        self.s.engine.snapshot.return_value = dict(view=self.v, events=[], cursor=0)
        self.s.engine.record.return_value = dict(view=self.v, events=[], cursor=0, read_only=True)
        s.media.collecting = (self.task, time.perf_counter()+10)
        self.token = s.login(next(k for k, person in s.keys.items() if person[0] == "HOUSEHOLD"))["token"]
        Thread(target=s.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(s.shutdown)

    def get(self, path, expected=200):
        conn = HTTPConnection(*self.s.server_address, timeout=3)
        try:
            conn.request("GET", "/api/v1/"+path, headers={"Authorization": "Bearer "+self.token})
            resp = conn.getresponse()
            body = resp.read()
            self.assertEqual(resp.status, expected, body[:140])
            return body if resp.getheader("Content-Type") == "video/mp4" else json.loads(body)
        finally:
            conn.close()

    def tick(self, deadline=None):
        with self.s.gate:
            return self.s.review_tick(deadline)

    def assert_review_closed(self):
        self.assertIsNone(self.tick())
        v = self.get("snapshot")["view"]
        self.assertFalse(v["review_pending"] or v.get("fold_sampling") or v.get("transfer"))
        self.assertTrue(v["line"]["held"] and v["line"]["available"])
        self.assertEqual(v["result"]["quality"], "NOT_ASSESSED")
        self.assertFalse((self.s.path/"release.json").exists())
        self.assertIsNone(self.s.media.release)
        self.assertEqual(self.get("tasks/"+self.task+"/video"), b"same-task")
        record = self.get("tasks/"+self.task+"/record")
        self.assertEqual(record["view"]["task_id"], self.task)
        self.assertTrue(record["read_only"])
        self.s.engine.submit.assert_not_called()
        self.s.engine.append_evaluation.assert_not_called()

    def test_review_begins_before_the_first_sampling_marker(self):
        self.s.media.collecting = None
        self.assertGreater(self.tick(), time.monotonic())
        v = self.get("snapshot")["view"]
        self.assertTrue(v["review_pending"])
        self.assertFalse(v.get("fold_sampling"))
        self.assertEqual(v["transfer"], "INSPECTING")
        self.assertFalse(v["line"]["available"])
        self.assertEqual(self.get("tasks/"+self.task+"/video", 409)["reason_code"], "VIDEO_PENDING")

    def test_collecting_is_pending_and_blocks_replay(self):
        self.assertGreater(self.tick(), time.monotonic())
        v = self.get("snapshot")["view"]
        self.assertTrue(v["review_pending"] and v["fold_sampling"])
        self.assertEqual(v["transfer"], "INSPECTING")
        self.assertFalse(v["line"]["available"])
        self.assertEqual(self.get("tasks/"+self.task+"/video", 409)["reason_code"], "VIDEO_PENDING")

    def test_missing_measurements_time_out_and_late_result_cannot_release(self):
        self.assertIsNotNone(self.tick())
        with patch("tools.simulation.a3.studio.publish") as publish:
            self.assertIsNone(self.tick(time.monotonic()-1))
            (self.s.path/"quality-input.json").write_text("{}", encoding="utf8")
            self.assert_review_closed()
            publish.assert_not_called()

    def test_bad_measurements_finish_unassessed_and_allow_read_only_replay(self):
        (self.s.path/"quality-input.json").write_text("{", encoding="utf8")
        self.assert_review_closed()
