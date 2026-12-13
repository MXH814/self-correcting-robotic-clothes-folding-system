"""Gateway, execution, and artifact compatibility without importing either partner's code."""
import contextlib
import io
import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from a3 import run
from a3.core import Engine
from a3.core.assembly import capability_id, load_centroids
from a3.core.authorization_probe import run as p1
from a3.core.demo import Lab
from a3.core.fixtures import FakeAdapter, FakeClock, HOUSEHOLD, intent
from a3.core.handoff import export
from a3.core.stale_alert import run as stale


class IntegrationTests(unittest.TestCase):
    def test_no_privileged_inputs_or_contradictory_holds(self):
        for change in (dict(material_points=[]), dict(future_quality="PASS"), dict(injection="yes"),
                       dict(phase="RELEASE", expected_hold=False),
                       dict(hold={"source": "geometry_diagnostic", "observation_id": "other",
                                  "status": "HELD", "evidence_ref": "g"}),
                       dict(hold={"source": "camera_gripper", "observation_id": "obs-2",
                                  "status": "NOT_HELD", "evidence_ref": "h"})):
            with self.subTest(change=change), Lab() as x:
                x.start()
                x.a.mutate_observation = lambda obs, p, c=change: obs.update(c)
                x.wait("WAITING_ASSISTANCE")
                self.assertFalse(x.a.executed)

    def test_capabilities_and_unknown_adapter_failure(self):
        for change in (dict(schema_version="future"), dict(clock_comparable=False),
                       dict(generation_barrier=False), dict(queue_visible=False),
                       dict(channels={}), dict(can_measure_rest=False),
                       dict(phase_rules={}), dict(operations=["NORMAL", "HALT"])):
            with self.subTest(change=change):
                c = FakeClock()
                device = FakeAdapter(c)
                device.caps.update(change)
                with self.assertRaises(ValueError):
                    Engine(device, clock=c)
                self.assertFalse(device.executed)
        with Lab() as x:
            x.start()
            x.a.poll = lambda timeout_ms: None
            x.step()
            self.assertEqual(x.view()["state"], "FAILED")
            self.assertEqual(x.view()["stop"], "UNCONFIRMED")

    def test_undeclared_method_never_upgrades_simulation_or_reads_arbitrary_weights(self):
        clock = FakeClock()
        device = FakeAdapter(clock)
        device.caps.update(source="simulation", mode="isolated_simulation")
        with self.assertRaisesRegex(ValueError, "SIMULATION_CAPABILITIES"):
            Engine(device, clock=clock, source="simulation")
        with self.assertRaisesRegex(ValueError, "REPLAY_ONLY"):
            Engine(device, clock=clock, source="simulation",
                   expected_capabilities=capability_id(device.caps))
        self.assertFalse(device.sent)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "centroids.json"
            meta = dict(context="fake", encoder="fake", window=1, max_gap_s=.1,
                        phase_thresholds={"LEFT": .5})
            path.write_text(json.dumps(dict(spec=meta, centers={"LEFT": [0]*512})), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "CENTROID_DIGEST"):
                load_centroids(path)

    def test_gateway_composed_with_real_scheduler_and_explicit_heartbeat(self):
        observed = []

        def test_gateway(engine, host, port):
            self.assertEqual((host, port), ("127.0.0.1", 8030))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                state = engine.snapshot(HOUSEHOLD)["view"]
                if state["state"] == "RUNNING":
                    observed.append(state["task_id"])
                    self.assertTrue(engine.heartbeat(HOUSEHOLD)["ok"])
                    engine.submit(intent(state, "TERMINATE"), HOUSEHOLD)
                if "START" in state["allowed"] and not observed:
                    request = intent({}, "START", profile_version="shirt-1", prepared=True)
                    engine.submit(request, HOUSEHOLD)
                if state["state"] == "TERMINATED" and state["stop"] == "CONFIRMED":
                    self.assertEqual(engine.record(HOUSEHOLD, observed[0])["view"]["state"], "TERMINATED")
                    return
                time.sleep(.02)
            self.fail("scheduler did not terminate the task")

        with tempfile.TemporaryDirectory() as tmp:
            with patch("a3.run.entry", return_value=test_gateway):
                run.main(["--serve", "--db", str(Path(tmp) / "service.db")])
        self.assertEqual(len(set(observed)), 1)

    def test_gateway_and_adapter_are_optional_but_missing_modules_are_not_silenced(self):
        for package, name in (("gateway", "serve"), ("adapter", "create_adapter")):
            exc = ModuleNotFoundError(name="a3."+package)
            with patch("a3.run.importlib.import_module", side_effect=exc):
                with self.assertRaisesRegex(ValueError, "MISSING_"+package.upper()):
                    run.entry(package, name)
            with patch("a3.run.importlib.import_module", return_value=types.SimpleNamespace()):
                with self.assertRaisesRegex(ValueError, "MISSING_ENTRYPOINT"):
                    run.entry(package, name)
            with patch("a3.run.importlib.import_module",
                       side_effect=ModuleNotFoundError(name="internal_dependency")):
                with self.assertRaises(ModuleNotFoundError):
                    run.entry(package, name)

    def test_cli_replay_without_engine_and_fresh_outdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, db = Path(tmp) / "new", Path(tmp) / "private.db"
            args = ["--case", "B", "--out", str(out), "--db", str(db)]
            with contextlib.redirect_stdout(io.StringIO()):
                run.main(args)
            trace = json.loads((out / "B.json").read_text(encoding="utf-8"))
            task = trace["record"]["view"]["task_id"]
            output = io.StringIO()
            with patch("a3.run.Engine", side_effect=AssertionError("engine built")), \
                    contextlib.redirect_stdout(output):
                run.main(["--db", str(db), "--record", task])
            self.assertEqual(json.loads(output.getvalue()), trace["record"])
            for bad in (args, ["--source", "simulation", "--case", "B"],
                        ["--serve", "--port", "0"]):
                with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                    run.main(bad)

    def test_handoff_joins_real_ids(self):
        trace = export()
        self.assertEqual(trace["retry"]["original"]["task_id"], trace["task_id"])
        messages = [r["message"] for r in trace["messages"]]
        self.assertTrue(all(m["task_id"] == trace["task_id"] for m in messages))
        order = next(m for m in messages if m.get("operation") == "RECOVERY")
        accepted = next(m for m in messages if m.get("event") == "ORDER_ACCEPTED")
        self.assertEqual(accepted["details"]["order"], order)
        self.assertEqual(next(m for m in messages if m.get("event") == "SEGMENT_FINISHED")
                         ["command_id"], order["command_id"])
        self.assertEqual(messages[-1]["state"], "COMPLETED")

    def test_same_historical_gap_four_branches(self):
        result = stale()
        self.assertAlmostEqual(result["historical"]["wall_delta_s"], 3.078)
        self.assertAlmostEqual(result["historical"]["sim_delta_s"], .25)
        self.assertEqual([v["dispatched"] for v in result["challenges"]], [1, 0, 0, 0])
        self.assertEqual([v["reason"] for v in result["challenges"]], [
            "EXECUTING_RECOVERY", "ALERT_NOT_RECONFIRMED", "THREE_UNUSABLE", "USER_PAUSE"])

    def test_acceptance_only_counterfactual_never_controls_a_device(self):
        report = p1(sample_count=1)
        self.assertEqual(len(report["cases"]), 10)
        self.assertEqual(report["guarded_excess"], 0)
        self.assertEqual(report["early_takeovers"], 0)
        self.assertEqual(report["acceptance_only_excess"], 3)
