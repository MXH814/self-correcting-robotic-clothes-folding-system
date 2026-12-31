"""The unified web entry can change episodes, never start motion on its own."""
import json
import threading
import unittest
from http.client import HTTPConnection
from queue import Queue
from unittest.mock import Mock

from tools.simulation.a3.studio_http import Studio, StudioHandler


class SceneEntry(unittest.TestCase):
    def setUp(self):
        self.station = s = Studio(0)
        self.addCleanup(s.server_close)
        self.addCleanup(s.finish)
        s.RequestHandlerClass = StudioHandler
        threading.Thread(target=s.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(s.shutdown)

    def request(self, route, body=None, status=200, origin=None):
        conn = HTTPConnection(*self.station.server_address, timeout=3)
        try:
            headers = {"Origin": origin or self.station.origin, "Content-Type": "application/json"}
            conn.request("GET" if body is None else "POST", route,
                         None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, raw[:100])
            return json.loads(raw) if route != "/" else raw.decode()
        finally:
            conn.close()

    def test_single_page_does_not_boot_isaac(self):
        page = self.request("/")
        self.assertIn('content="width=device-width, initial-scale=1"', page)
        self.assertNotIn("<iframe", page)
        for scene in "ABC":
            self.assertEqual(page.count(f'name="scene" value="{scene}"'), 1)
        self.assertIn('id="sceneToggle"', page)
        self.assertIn('id="prepared"', page)
        self.assertEqual(self.request("/studio")["phase"], "idle")
        self.assertIsNone(self.station.process)

    def test_only_local_current_and_explicit_selection(self):
        v = self.request("/studio")
        obj = dict(nonce=v["nonce"], version=v["version"], case="C")
        self.request("/studio/select", obj, 403, origin="http://other.invalid")
        self.request("/studio/select", dict(obj, nonce="wrong"), 403)
        self.request("/studio/select", dict(obj, version="stale"), 409)
        self.request("/studio/select", dict(obj, case="unknown"), 422)
        self.request("/studio/join", obj, 409)
        self.request("/api/v1/intents", {"action": "START"}, 409)
        self.assertIsNone(self.station.process)

    def test_exclusive_reset_and_fresh_generation(self):
        # No worker consuming jobs in this deterministic transition test.
        s = Studio.__new__(Studio)
        s.gate, s.requests = threading.RLock(), Queue()
        s.version, s.phase, s.closing = "first", "idle", False
        s.process = s.control = None
        self.assertTrue(s.select("C", "first"))
        self.assertNotEqual(s.version, "first")
        self.assertEqual(s.requests.get_nowait(), ("C", s.version))
        self.assertFalse(s.select("B", "first"))
        self.assertFalse(s.select("A", s.version))
        self.assertTrue(s.requests.empty())

    def test_switch_gate_covers_motion_rest_review_and_actual_delivery(self):
        s = Studio.__new__(Studio)
        s.closing, s.phase, s.last_intent, s.measured = False, "active", 0, False
        v = dict(task_id=None, allowed=["START"], state="READY", stop="CONFIRMED")
        self.assertTrue(s.switchable(v))
        v["task_id"] = "this"
        for state in ("READY", "RUNNING", "PAUSED", "RECOVERING", "WAITING_ASSISTANCE"):
            self.assertFalse(s.switchable(dict(v, state=state)))
        v.update(state="COMPLETED", result={"quality": "PASS"})
        self.assertFalse(s.switchable(v))
        s.measured, s.media = True, Mock()
        for stage in (None, "INSPECTING", "WAITING", "OUTFEED"):
            s.media.transfer.return_value = stage
            self.assertFalse(s.switchable(v))
        s.media.transfer.return_value = "DELIVERED"
        self.assertTrue(s.switchable(v))
        self.assertFalse(s.switchable(dict(v, pending_stop=True)))
        self.assertFalse(s.switchable(dict(v, stop="UNCONFIRMED")))
        self.assertTrue(s.switchable(dict(v, state="TERMINATED")))
        self.assertTrue(s.switchable(dict(v, result={"quality": "FAIL"})))
