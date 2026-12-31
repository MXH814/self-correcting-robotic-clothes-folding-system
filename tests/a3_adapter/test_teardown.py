"""Teardown behavior on an isolated byte pipe, without a simulation or device."""
from multiprocessing import Pipe
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from a3.adapter.sleeve import read, write
from tools.simulation.a3 import live_scene, live_web


class FeedbackClose(unittest.TestCase):
    def setUp(self):
        reader, self.writer = Pipe()
        self.addCleanup(self.writer.close)
        self.addCleanup(reader.close)
        self.link = SimpleNamespace(pipe=reader, caps={"device_session": "test"})

    def test_heartbeat_in_flight_is_drained_before_close(self):
        for _ in range(2):
            write(self.writer, dict(event="HEARTBEAT", device_session="test"))
        write(self.writer, dict(closed="test"))
        live_web.close_link(self.link)
        self.assertTrue(self.link.pipe.closed)
        self.assertEqual(read(self.writer), dict(close=True, device_session="test"))

    def test_stale_ack_and_late_evidence_fail_the_run(self):
        for row in (dict(closed="old"), dict(event="HEARTBEAT", device_session="old"),
                    dict(event="HALT_ACK", device_session="test"), dict(event="REST_SAMPLES"),
                    dict(event="SEGMENT_FINISHED"), dict(closed="test", extra=True)):
            reader, writer = Pipe()
            with self.subTest(row=row), reader, writer:
                write(writer, row)
                with self.assertRaisesRegex(ValueError, "UNEXPECTED_FEEDBACK"):
                    live_web.close_link(SimpleNamespace(pipe=reader, caps=self.link.caps))
                self.assertTrue(reader.closed)

    def test_heartbeats_do_not_extend_deadline(self):
        write(self.writer, dict(event="HEARTBEAT", device_session="test"))
        with patch.object(live_web, "perf_counter", side_effect=[1., 1.1, 3.1]):
            with self.assertRaisesRegex(TimeoutError, "CLOSE_TIMEOUT"):
                live_web.close_link(self.link)
        self.assertTrue(self.link.pipe.closed)

    def test_broken_peer_does_not_pass_as_an_ack(self):
        self.writer.close()
        with self.assertRaises((EOFError, OSError)):
            live_web.close_link(self.link)
        self.assertTrue(self.link.pipe.closed)

    def device(self, message, active=False, confirmed=None):
        port = SimpleNamespace(caps=self.link.caps, locked=not active, active=active, order=None,
                               confirmed=confirmed)
        scene = SimpleNamespace(p=port, emergency=Mock(), passive_work=Mock(return_value=False))
        for _ in range(12):
            write(self.link.pipe, dict(ping=True))
        write(self.link.pipe, message)
        with patch.object(live_scene, "clock", return_value=10.):
            live_scene.Sleeve.loop(scene, self.writer, ())
        self.assertEqual(read(self.link.pipe), dict(caps=self.link.caps))
        for _ in range(12):
            self.assertEqual(read(self.link.pipe), dict(stamp=10.))
        self.assertEqual(read(self.link.pipe), dict(closed="test"))
        self.assertFalse(self.link.pipe.poll(0))
        return scene

    def test_idle_device_sends_transport_ack_only(self):
        self.device(dict(close=True, device_session="test")).emergency.assert_not_called()

    def test_confirmed_device_checks_for_passive_work_before_teardown(self):
        scene = self.device(dict(close=True, device_session="test"), confirmed="last-stop")
        scene.passive_work.assert_called_once_with()
        scene.emergency.assert_not_called()

    def test_active_device_brakes_before_ack(self):
        self.device(dict(close=True, device_session="test"), active=True).emergency.assert_called_once()

    def test_stale_session_cannot_close_link(self):
        with self.assertRaisesRegex(ValueError, "INVALID_CLOSE"):
            self.device(dict(close=True, device_session="old"))

    def test_non_boolean_close_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "INVALID_CLOSE"):
            self.device(dict(close=1, device_session="test"))
