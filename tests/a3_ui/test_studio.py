"""Workstation-only gateway tests. No SDK, application window or GPU is needed."""

import json
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import Mock, patch

from a3.adapter.sleeve import PROFILE
from a3.core.guards import SCHEMA
from tools.simulation.a3.studio import Studio
from tools.simulation.a3.studio_http import StudioHandler


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.preview = self.root / "media/preview.jpg"
        self.preview.parent.mkdir()
        self.preview.write_bytes(b"preview")
        self.view = {
            "schema_version": SCHEMA,
            "source": "simulation",
            "state": "READY",
            "task_id": None,
            "allowed": ["START"],
            "profile_version": PROFILE.version,
            "pending_stop": False,
            "stop": "CONFIRMED",
        }
        self.engine = Mock()
        self.engine.snapshot.return_value = {"view": self.view, "events": [], "cursor": 0}
        self.engine.submit.return_value = {"disposition": "QUEUED"}
        # Every accepted selection is captured. Tests cannot start Kit.
        self.capture = Mock()
        with patch.object(Studio, "worker", self.capture):
            self.site = s = Studio(0)
        s.dispatcher.join(1)
        self.addCleanup(s.server_close)
        self.addCleanup(s.finish)
        s.RequestHandlerClass = StudioHandler
        s.engine, s.path, s.phase, s.choice = self.engine, self.root, "active", "B"
        s.initialized = True
        s.recordings = {k: self.root / (k + ".webm") for k in "ABC"}
        thread = Thread(target=s.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(s.shutdown)

    def request(self, path, status, data=None, headers=None):
        c = HTTPConnection(*self.site.server_address, timeout=4)
        fields = {"Origin": self.site.origin, "Content-Type": "application/json", **(headers or {})}
        try:
            body = None if data is None else json.dumps(data)
            c.request("POST" if data is not None else "GET", path, body, fields)
            r = c.getresponse()
            result = r.read()
            self.assertEqual(r.status, status, path)
            return (
                json.loads(result) if r.getheader("Content-Type").startswith("application/json") else result
            )
        finally:
            c.close()

    def selection(self, **extra):
        return {"version": self.site.version, "nonce": self.site.nonce, **extra}

    def test_menu_selects_only_one_new_episode(self):
        for path in ("/", "/task"):
            html = self.request(path, 200)
            self.assertIn(b"/shirt-home.png", html)
            self.assertEqual(html.count(b'name="scenario"'), 3)
        self.assertFalse(self.site.overview()["recordings"])
        old = self.selection(case="C")
        self.request("/studio/select", 422, self.selection(case="D"))
        self.request("/studio/select", 202, old)
        self.assertEqual(self.site.requests.get_nowait(), ("C", self.site.version))
        self.request("/studio/select", 409, old)
        self.assertTrue(self.site.requests.empty())
        self.engine.submit.assert_not_called()

    def test_visible_preload_reuses_b_without_starting(self):
        self.site.window = True
        self.request("/studio/present", 200, self.selection())
        self.assertTrue(self.site.requests.empty())
        self.request("/studio/select", 202, self.selection(case="A"))
        self.assertTrue(self.site.request_window)
        self.engine.submit.assert_not_called()

    def test_switch_requires_confirmed_rest_and_completed_review(self):
        s = self.site
        for state in ("VALIDATING", "RUNNING", "RECOVERING", "PAUSED", "WAITING_ASSISTANCE", "COMPLETED"):
            with self.subTest(state=state):
                self.view.update(state=state, task_id="task")
                self.request("/studio/select", 409, self.selection(case="A"))
                self.request("/studio/off", 409, self.selection())
        s.measured = True
        for stop, pending in (("STOPPING", False), ("UNCONFIRMED", False), ("CONFIRMED", True)):
            self.view.update(stop=stop, pending_stop=pending)
            self.assertFalse(s.switchable())
        self.view.update(stop="CONFIRMED", pending_stop=False)
        s.last_intent = time.monotonic()
        self.assertFalse(s.switchable())
        s.last_intent = 0
        self.request("/studio/off", 202, self.selection())
        self.assertEqual(s.requests.get_nowait()[0], "off")

    def test_server_preparation_and_current_scene_only(self):
        self.request("/studio/join", 409, self.selection(version="previous"))
        session = self.request("/studio/join", 200, self.selection())
        self.assertEqual(session["role"], "HOUSEHOLD")
        auth = {"Authorization": "Bearer " + session["token"]}
        payload = {"profile_version": PROFILE.version}
        intent = {
            "action": "START",
            "request_id": "start",
            "idempotency_key": "start",
            "task_id": None,
            "control_generation": None,
            "payload": payload,
        }
        self.request("/api/v1/intents", 422, {**intent, "payload": {**payload, "prepared": True}}, auth)
        self.engine.submit.assert_not_called()
        self.request("/api/v1/intents", 202, intent, auth)
        self.assertIs(self.engine.submit.call_args[0][0]["payload"]["prepared"], True)
        self.preview.unlink()
        self.request("/api/v1/intents", 202, intent, auth)
        self.assertIs(self.engine.submit.call_args[0][0]["payload"]["prepared"], False)

    def test_missing_or_stale_evidence(self):
        self.assertTrue(self.site.starting_ok(self.view))
        for change in (
            {"task_id": "old"},
            {"state": "RUNNING"},
            {"stop": "STOPPING"},
            {"pending_stop": True},
            {"allowed": []},
            {"profile_version": "other"},
        ):
            self.assertFalse(self.site.starting_ok({**self.view, **change}))
        self.site.initialized = False
        self.assertFalse(self.site.starting_ok(self.view))

    def test_recording_availability_and_seek(self):
        self.request("/B.webm", 404)
        self.site.recordings["B"].write_bytes(b"012345")
        self.assertEqual(self.request("/studio", 200)["recordings"], ["B"])
        self.assertEqual(self.request("/B.webm", 200), b"012345")
        self.assertEqual(self.request("/B.webm", 206, headers={"Range": "bytes=2-4"}), b"234")
        self.assertEqual(self.request("/B.webm", 206, headers={"Range": "bytes=-2"}), b"45")
        self.request("/B.webm", 416, headers={"Range": "bytes=40-"})
        self.engine.submit.assert_not_called()

    def test_boot_failure_can_be_retried_without_starting_isaac(self):
        with (
            patch.object(Studio, "boot", side_effect=RuntimeError("BUSY")),
            patch("traceback.print_exc"),
            Studio(0) as site,
        ):
            try:
                self.assertTrue(site.select("B", site.version, present=True))
                until = time.monotonic() + 2
                while site.phase != "error" and time.monotonic() < until:
                    time.sleep(0.01)
                state = site.overview()
                self.assertEqual(state["phase"], "error")
                self.assertTrue(state["available"])
                self.assertFalse(state["linked"])
                self.assertIn("Isaac", state["message"])
            finally:
                site.finish()
