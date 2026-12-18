"""Authenticated media is separate from motion and the legacy archive."""
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from a3.core.guards import SCHEMA
from a3.gateway.server import Gateway
from tools.simulation.a3.live_media import TaskMedia


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.media = TaskMedia(self.root, "ffmpeg")
        self.task = "a"*32
        self.folder = self.root / self.task
        self.folder.mkdir()
        (self.root/"preview.jpg").write_bytes(b"ready")
        self.view = dict(schema_version=SCHEMA, source="simulation",
                         task_id=self.task, state="TERMINATED", pending_stop=False)
        self.engine = Mock()
        self.engine.snapshot.return_value = dict(view=self.view, events=[], cursor=0)
        self.engine.record.return_value = dict(view=self.view)
        self.server = Gateway(self.engine, media=self.media)
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.home, self.admin = [self.server.login(k)["token"] for k in self.server.keys]
        self.route = "tasks/"+self.task+"/video"

    def get(self, path, code=200, token=None, **extra):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            headers = {"Authorization": "Bearer "+(self.home if token is None else token), **extra}
            conn.request("GET", "/api/v1/"+path, headers=headers)
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, code, body[:200])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            return response.headers, body
        finally:
            conn.close()

    def test_auth_origin_and_source(self):
        for route in ("camera/latest", self.route):
            self.get(route, 401, token="expired")
            self.get(route, 403, token=self.admin)
            self.get(route, 403, Origin="https://example.org")
            self.server.source = "synthetic"
            self.get(route, 404)
            self.server.source = "simulation"
        self.get("tasks/../video", 404)
        self.get("camera/latest?task_id="+self.task, 422)
        self.view["reason_code"] = "DEVICE_BUSY"
        self.get("camera/latest", 403)

    def test_preview_not_substituted_for_missing_or_foreign_task(self):
        (self.folder/"00000002-motion.jpg").write_bytes(b"motion")
        (self.folder/"00000003-motion.part").write_bytes(b"partial")
        self.view["task_id"] = None
        self.assertEqual(self.get("camera/latest")[1], b"ready")
        self.view["task_id"] = self.task
        headers, body = self.get("camera/latest")
        self.assertEqual(body, b"motion")
        self.assertEqual(headers["X-Task"], self.task)
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        self.get("camera/latest", 204, **{"X-Frame":headers["X-Frame"]})
        self.view["task_id"] = "b"*32
        self.get("camera/latest", 204)
        self.get(self.route, 403)
        self.engine.record.side_effect = PermissionError("TASK_NOT_VISIBLE")
        self.get(self.route, 403)

    def test_only_terminal_record_and_matching_task_video(self):
        self.view["state"] = "RUNNING"
        self.get(self.route, 409)
        self.view.update(state="TERMINATED", pending_stop=True)
        self.get(self.route, 409)
        self.view["pending_stop"] = False
        self.get(self.route, 404)
        (self.folder/"00000001-observation.jpg").write_bytes(b"observation")
        (self.folder/"replay.mp4").write_bytes(b"one-task")
        headers, body = self.get(self.route)
        self.assertEqual(body, b"one-task")
        self.assertEqual(headers["X-Task"], self.task)
        self.assertEqual(headers["X-Motion"], "0")
        self.assertEqual(headers["Content-Type"], "video/mp4")
        self.engine.submit.assert_not_called()
        self.engine.heartbeat.assert_not_called()

    def test_encoder_failure_does_not_publish_partial_video(self):
        (self.folder/"00000001-observation.jpg").write_bytes(b"first")
        (self.folder/"00000002-motion.jpg").write_bytes(b"second")

        def encode(command, **options):
            self.assertEqual(options["input"], b"firstsecond")
            Path(command[-1]).write_bytes(b"test")

        with patch("tools.simulation.a3.live_media.subprocess.run") as run:
            run.side_effect = OSError("missing encoder")
            self.get(self.route, 503)
            self.assertFalse((self.folder/"replay.mp4").exists())
            run.side_effect = encode
            self.assertEqual(self.get(self.route)[0]["X-Motion"], "1")
            self.assertEqual(self.get(self.route)[1], b"test")
            self.assertEqual(run.call_count, 2)
