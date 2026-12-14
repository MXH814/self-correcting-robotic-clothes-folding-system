"""The public web composition can exercise both ports without Isaac or a browser."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from a3 import run
from a3.core import Engine
from a3.core.demo import Lab
from a3.core.fixtures import HOUSEHOLD, FakeAdapter, FakeClock, intent


class CompositionTests(unittest.TestCase):
    def test_select_the_explicit_execution_port_and_keep_the_requested_fixture(self):
        calls = []

        def factory(config):
            calls.append(config["mode"])
            sink = config["sink"]
            self.assertIs(sink.clock, config["clock"])
            self.assertEqual(sink.scenario, "B")
            sink.caps["adapter_version"] = "joined-test/1"
            return sink

        def serve(engine, host, port):
            calls.append(engine._rt.caps["adapter_version"])
            self.assertTrue(engine._rt.measure_at_entry)
            self.assertEqual(engine.snapshot(HOUSEHOLD)["view"]["remaining"]["attempts"], 1)
            self.assertEqual(host, "127.0.0.1")
            self.assertEqual(engine.snapshot(HOUSEHOLD)["view"]["source"], "synthetic")

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new" / "controller.sqlite3"
            ports = {("adapter", "create_adapter"): factory, ("gateway", "serve"): serve}
            with patch("a3.run.entry", side_effect=lambda *key: ports[key]):
                run.main(["--serve", "--with-adapter", "--case", "B", "--db", str(path)])
            self.assertTrue(path.is_file())
        self.assertEqual(calls, ["synthetic", "joined-test/1"])

    def test_no_fallback_or_mixed_software_and_simulation_modes(self):
        for args in ([], ["--serve", "--source", "simulation"], ["--record", "x"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run.main(["--with-adapter", *args])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missing.sqlite3"
            errors = io.StringIO()
            missing = patch("a3.run.entry", side_effect=ValueError("MISSING_ADAPTER"))
            with missing, contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                run.main(["--serve", "--with-adapter", "--db", str(path)])
            self.assertIn("MISSING_ADAPTER", errors.getvalue())
            self.assertFalse(path.exists())

    def test_adjustments_are_copy_only_and_follow_live_authority(self):
        class Alternative(FakeAdapter):
            def __init__(self, *args):
                super().__init__(*args)
                self.caps["adjustments"] = ["left", "right"]

        with patch("a3.core.demo.FakeAdapter", Alternative), Lab() as x:
            self.assertEqual(x.view()["adjustments"], [])
            x.start()
            x.help()
            self.assertFalse(x.view()["adjustments"])
            x.command("TAKE_CONTROL")
            view = x.view()
            self.assertEqual(view["adjustments"], ["left", "right"])
            view["adjustments"].append("realign")
            refused = x.submit(intent(view, "ADJUST", adjustment_id="realign"))
            self.assertEqual(refused["reason_code"], "UNSUPPORTED_ADJUSTMENT")
            observer = dict(x.user, session_id="read-only")
            self.assertEqual(x.e.snapshot(observer)["view"]["adjustments"], [])
            self.assertEqual(x.record()["view"]["adjustments"], [])
            x.command("ADJUST", adjustment_id="right")
            self.assertEqual(x.view()["adjustments"], [])
            x.until(lambda v: "RETURN" in v["allowed"])
            self.assertEqual(x.a.executed[-1]["adjustment_id"], "right")
            self.assertEqual(x.view()["adjustments"], ["left", "right"])
            x.command("RETURN")
            self.assertEqual(x.view()["adjustments"], [])
            x.wait("COMPLETED", "CONFIRMED")

    def test_no_duplicate_adjustments_or_ambiguous_attestation_flag(self):
        clock = FakeClock()
        for options in ({"adjustments": ["a", "a"]}, {"can_attest_undispatched": 1}):
            device = FakeAdapter(clock)
            device.caps.update(options)
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "INVALID_CAPABILITIES"):
                Engine(device, clock=clock)
            self.assertEqual(device.sent, [])
