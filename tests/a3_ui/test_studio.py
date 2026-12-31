"""The local line changes garments only after a confirmed handoff."""
import json
from pathlib import Path
import threading
import unittest
from http.client import HTTPConnection
from queue import Queue
from unittest.mock import Mock, patch

from tools.simulation.a3.studio_http import Studio, StudioHandler


class LineEntry(unittest.TestCase):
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
        self.assertNotIn('name="scene"', page)
        self.assertNotIn("选择场景", page)
        self.assertIn('id="lineBar"', page)
        self.assertIn("一次装入 10 件上衣", page)
        self.assertEqual(self.request("/studio")["total"], 10)
        self.assertIn("本件后停线", page)
        self.assertIn('id="prepared"', page)
        self.assertEqual(self.request("/studio")["phase"], "idle")
        self.assertIsNone(self.station.process)

    def test_replay_encoding_does_not_delay_handoff_and_shutdown_flushes_it(self):
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        media, engine = Mock(), Mock()
        engine.record.return_value = {"view": {"task_id": "done"}}
        engine.history.return_value = {"items": [{"task_id": "done"}]}
        media.transfer.return_value = "DELIVERED"

        def encode(task):
            entered.set()
            if release.wait(5):
                finished.set()

        media.video.side_effect = encode
        module = "tools.simulation.a3.studio."
        try:
            with patch(module+"save") as save, patch(module+"export"), patch(module+"project"), patch(module+"with_camera"):
                self.station.remember(Path("unused"), media, engine, 1, "done")
                save.assert_called_once()
            self.assertTrue(entered.wait(1))
            self.assertIs(self.station.archive["done"][1], media)
            self.assertTrue(self.station.encoder_thread.is_alive())
            self.assertFalse(finished.is_set())
        finally:
            release.set()
        self.station.shutdown_kit()
        self.assertTrue(finished.is_set())
        media.video.assert_called_once_with("done")
        self.assertIsNone(self.station.encoder_thread)

    def test_only_local_current_and_explicit_start(self):
        v = self.request("/studio")
        obj = dict(nonce=v["nonce"], version=v["version"])
        self.request("/studio/start", obj, 403, origin="http://other.invalid")
        self.request("/studio/start", dict(obj, nonce="wrong"), 403)
        self.request("/studio/start", dict(obj, version="stale"), 409)
        self.request("/studio/start", dict(obj, case="B"), 422)
        self.request("/studio/select", dict(obj, case="A"), 404)
        self.request("/studio/next", obj, 409)
        self.request("/studio/resume", obj, 409)
        self.request("/studio/drain", obj, 403)
        self.request("/studio/join", obj, 409)
        self.request("/api/v1/intents", {"action": "START"}, 409)
        self.assertIsNone(self.station.process)

    @staticmethod
    def isolated():
        # No worker consuming jobs in these deterministic transition tests.
        s = Studio.__new__(Studio)
        s.gate, s.requests = threading.RLock(), Queue()
        s.version, s.phase, s.closing = "first", "idle", False
        s.process = s.control = None
        s.archive = {}
        return s

    def test_exclusive_reset_and_fresh_generation(self):
        s = self.isolated()
        self.assertFalse(s.select("A", "first"))
        self.assertTrue(s.select("line", "first"))
        self.assertNotEqual(s.version, "first")
        self.assertEqual(s.piece, 1)
        self.assertTrue(s.feeding)
        self.assertEqual(s.requests.get_nowait(), ("line", s.version))
        self.assertFalse(s.select("line", "first"))
        self.assertFalse(s.select("line", s.version))
        self.assertTrue(s.requests.empty())

    def operating(self):
        s = self.isolated()
        s.phase, s.last_intent, s.measured = "active", 0, True
        s.driver, s.feeding, s.sent, s.piece = "driver", True, 0, 1
        s.control, s.engine, s.media = Mock(), Mock(), Mock()
        s.media.transfer.return_value = "DELIVERED"
        s.media.metrics.matches.return_value = True
        s.media.latest.return_value = (390, "frame")
        v = dict(task_id="garment", allowed=[], state="COMPLETED", stop="CONFIRMED",
                 result={"quality": "PASS"})
        s.view = lambda: v
        return s, v

    def test_batch_rejects_a_reused_mesh_and_an_unrelated_clock(self):
        from tools.simulation.a3.conveyor import DISTANCE
        from tools.simulation.a3.studio import matches_load, read_batch

        rows = [dict(piece=i, mesh=f"/World/g{i}", carrier=f"/World/c{i}",
                     particle_system=f"/World/p{i}", start_x_m=i*DISTANCE) for i in range(1, 11)]
        manifest = dict(pid=81, loaded_step=183, items=rows)
        raw = json.dumps(manifest).encode()
        batch = read_batch(raw, 81)
        first = dict(rows[0], batch_size=10, loaded_step=183, first_step=183, batch_sha256=batch[2],
                     previous_step=None)
        second = dict(first, **rows[1], previous_step=2340, first_step=2341)
        self.assertTrue(matches_load(first, 1, *batch, 183))
        self.assertTrue(matches_load(second, 2, *batch, 2340))
        for change in (dict(first_step=183), dict(previous_step=2341), dict(batch_sha256="stale"),
                       dict(mesh=rows[0]["mesh"]), dict(batch_size=11), dict(loaded_step=2)):
            self.assertFalse(matches_load(dict(second, **change), 2, *batch, 2340))
        self.assertFalse(matches_load(second, 2, *batch, 2339))
        with self.assertRaisesRegex(RuntimeError, "BAD_PREPARATION"):
            read_batch(raw, 82)
        for key in ("mesh", "particle_system", "carrier", "piece", "start_x_m"):
            bad = rows[:-1] + [dict(rows[-1], **{key: rows[0][key]})]
            with self.assertRaisesRegex(RuntimeError, "BAD_PREPARATION"):
                read_batch(json.dumps(dict(manifest, items=bad)).encode(), 81)

    def test_no_removal_of_delivered_item_and_no_implicit_disposal(self):
        s, v = self.operating()
        self.assertFalse(s.select("line", "first", remove=True))
        s.media.transfer.return_value = "BLOCKED"
        self.assertFalse(s.select("line", "first"))
        v.update(state="READY", task_id=None, allowed=["START"])
        self.assertFalse(s.select("line", "first", remove=True))
        self.assertTrue(s.requests.empty())

    def test_one_receipt_one_autofeed_and_no_duplicate(self):
        s, v = self.operating()
        self.assertEqual(s.line_state(v)["sent"], 1)
        for args in (("stale", "driver", "garment", "390"), ("first", "other", "garment", "390"),
                     ("first", "driver", "different", "390"), ("first", "driver", "garment", "389")):
            self.assertFalse(s.advance(*args))
        args = ("first", "driver", "garment", "390")
        s.media.metrics.matches.return_value = False
        self.assertFalse(s.advance(*args))
        s.media.metrics.matches.return_value = True
        self.assertTrue(s.advance(*args))
        self.assertEqual((s.piece, s.sent), (2, 1))
        self.assertFalse(s.advance(*args))
        self.assertEqual(s.requests.qsize(), 1)

    def test_tenth_ends_batch_and_rejects_both_automatic_and_manual_eleventh(self):
        s, v = self.operating()
        s.piece, s.sent = 10, 9
        s.media.transfer.return_value = "OUTFEED"
        self.assertFalse(s.line_state(v)["finished"])
        s.media.transfer.return_value = "DELIVERED"
        status = s.line_state(v)
        self.assertEqual((status["piece"], status["total"], status["sent"]), (10, 10, 10))
        self.assertTrue(status["finished"])
        self.assertFalse(status["feeding"])
        self.assertFalse(s.advance("first", "driver", "garment", "390"))
        self.assertFalse(s.select("line", "first"))
        self.assertTrue(s.requests.empty())
        self.assertTrue(s.select("off", "first"))

    def test_removed_item_is_never_a_delivery(self):
        s, v = self.operating()
        v.update(state="TERMINATED", result=dict(quality="NOT_ASSESSED"))
        s.media.transfer.return_value = None
        self.assertFalse(s.advance("first", "driver", "garment", "390"))
        self.assertTrue(s.select("line", "first", remove=True))
        self.assertTrue(s.remove_previous)
        self.assertEqual((s.piece, s.sent), (2, 0))

    def test_drain_and_faults_never_advance(self):
        s, v = self.operating()
        args = ("first", "driver", "garment", "390")
        for stage in (None, "INSPECTING", "WAITING", "OUTFEED", "BLOCKED"):
            s.media.transfer.return_value = stage
            self.assertFalse(s.advance(*args))
            self.assertEqual(s.line_state(v)["sent"], 0)
        self.assertTrue(s.line_state(v)["held"])
        s.media.transfer.return_value = "DELIVERED"
        v["pending_stop"] = True
        self.assertFalse(s.advance(*args))
        v["pending_stop"] = False
        self.assertFalse(s.drain("other"))
        self.assertTrue(s.drain("first"))
        self.assertFalse(s.advance(*args))
        self.assertTrue(s.requests.empty())

    @patch("tools.simulation.a3.studio.shutil.disk_usage")
    @patch("tools.simulation.a3.studio.WORK")
    def test_low_space_does_not_double_count_or_skip_a_number(self, work, usage):
        s, v = self.operating()
        work.exists.return_value = True
        usage.return_value.free = 1024
        self.assertFalse(s.advance("first", "driver", "garment", "390"))
        self.assertFalse(s.feeding)
        self.assertTrue(s.requests.empty())
        self.assertEqual((s.piece, s.line_state(v)["sent"]), (1, 1))
        usage.return_value.free = 4 * 1024**3
        self.assertTrue(s.select("line", "first"))
        self.assertEqual((s.piece, s.sent), (2, 1))

    def test_across_item_history_pages_keep_order_and_filter(self):
        s, _ = self.operating()
        s.piece = 16
        s.engine.history.return_value = {"items": []}
        s.archive = {n: (dict(piece=n, outcome="FAILED" if n == 6 else "COMPLETED"), None)
                     for n in range(1, 16)}
        first = s.history({}, None, None)
        self.assertEqual([r["piece"] for r in first["items"]], list(range(15, 3, -1)))
        self.assertEqual(first["next_before"], 4)
        self.assertEqual([r["piece"] for r in s.history({}, None, 4)["items"]], [3, 2, 1])
        self.assertEqual([r["piece"] for r in s.history({}, "FAILED", None)["items"]], [6])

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
