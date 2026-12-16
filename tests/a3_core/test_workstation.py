"""Published data and in-memory faults only. No SDK, reviewer, or network required."""

import csv
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from a3.core import pilot_report as pilot
from a3.core import workstation as ws
from a3.core.assembly import simulation_options
from a3.core.replay import read


class LabTests(unittest.TestCase):
    def test_capability_pin_does_not_authorize_online_control(self):
        caps = read(ws.ZHANG / "ipc.json")["caps"]
        ws.lab_profile(caps)
        ws.lab_profile(dict(caps, device_session="new-process"))
        for delta in (
            {"operations": ["HALT", "NORMAL"]},
            {"stages": ["LEFT"]},
            {"mode": "isolated_simulation"},
            {"channels": {}},
            {"adapter_version": "isaac-ipc-rest/2"},
        ):
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "LAB_PROFILE"):
                ws.lab_profile(dict(caps, **delta))

    def test_simulator_rejects_crossed_modes_and_bad_pins_before_loading_assets(self):
        config = {
            "mode": "isolated_simulation",
            "profile": {},
            "adapter": {"mode": "isolated_simulation"},
            "capabilities_sha256": ws.LAB_SHA,
            "centroids": "absent",
        }
        for change, code in (
            ({"adapter": {"mode": "synthetic"}}, "ISOLATED_SIMULATION_CONFIG"),
            ({"profile": {"unregistered": True}}, "INVALID_SIMULATION_PROFILE"),
            ({"capabilities_sha256": "g" * 64}, "PIN_SIMULATOR_CAPABILITIES"),
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, code):
                simulation_options(dict(config, **change))

    def test_qpc_must_have_enough_probes_and_a_conservative_error_bound(self):
        self.assertAlmostEqual(ws.clock_bound([[1, 1.001, 1.002]] * 12), 0.001)
        for probes in ([[1, 1, 1]] * 11, [[1, 3, 2]] * 12, [[1, 1.004, 1.008]] * 12):
            with self.assertRaisesRegex(ValueError, "CLOCK_"):
                ws.clock_bound(probes)

    def test_partial_download_is_rejected_before_unpacking(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / ws.IPC
            path.write_bytes(b"incomplete")
            with self.assertRaisesRegex(ValueError, "RELEASE_DIGEST"):
                ws.unpack(path, Path(td) / "unpacked")
            self.assertFalse((Path(td) / "unpacked").exists())

    def trace_pair(self):
        caps = read(ws.ZHANG / "ipc.json")["caps"]
        common = {
            "source": "simulation",
            "device_session": caps["device_session"],
            "schema_version": caps["schema_version"],
            "task_id": "task",
            "control_generation": 2,
            "command_id": "halt",
            "stop_request_id": "stop",
        }
        order = dict(common, operation="HALT", last_command_id="step", accepted_at=1.0, sequence_no=3)
        samples = [
            {"wall_s": 1.1 + i * 0.02, "velocities": dict.fromkeys(caps["channels"], 0.0)} for i in range(6)
        ]
        ack = dict(common, sequence_no=1, event="HALT_ACK")
        end = dict(
            common,
            sequence_no=2,
            event="REST_SAMPLES",
            clock_domain=caps["clock_domain"],
            last_command_id="step",
            queue_empty=True,
            segment_active=False,
            barrier_installed=True,
            samples=samples,
        )
        core = {
            "order": order,
            "proof": "stop",
            "stop": "CONFIRMED",
            "sync": {"probes": [[0.5, 0.5, 0.5]] * 12, "error_s": 0},
            "messages": [
                {"message": ack, "received": 1.02, "accepted_end": 1.03, "stop": "STOPPING"},
                {"message": end, "received": 1.21, "accepted_end": 1.22, "stop": "CONFIRMED"},
            ],
        }
        action = {
            "task_id": "task",
            "command_id": "step",
            "control_generation": 1,
            "sequence_no": 2,
            "device_session": caps["device_session"],
            "received": 0.7,
            "dispatch": 0.8,
            "completed": 0.9,
        }
        device = {
            "order": deepcopy(order),
            "halt_received": 1.01,
            "action": action,
            "cancelled": ["waiting"],
            "dispatches_before": 1,
            "dispatches_after": 1,
        }
        return core, device, caps

    def test_rejects_bad_clock_action_feedback_ack_and_speed(self):
        self.assertEqual(ws.trace(*self.trace_pair(), 0), 2)
        for fault, reason in (
            ("clock", "CLOCK_BOUND"),
            ("action", "ACTION_BINDING"),
            ("feedback", "FEEDBACK_BINDING"),
            ("ack", "PREMATURE_REST"),
            ("speed", "REST_MOTION"),
            ("dispatch", "POST_STOP_DISPATCH"),
        ):
            core, device, caps = self.trace_pair()
            last = core["messages"][-1]["message"]
            if fault == "clock":
                core["sync"]["error_s"] = 0.1
            elif fault == "action":
                device["action"]["task_id"] = "other"
            elif fault == "feedback":
                last["sequence_no"] = 3
            elif fault == "ack":
                core["messages"][0]["stop"] = "CONFIRMED"
            elif fault == "speed":
                last["samples"][1]["velocities"]["left.fftip_opening"] = 0.006
            else:
                device["dispatches_after"] += 1
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, reason):
                ws.trace(core, device, caps, 0)


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.files = tempfile.TemporaryDirectory()
        self.addCleanup(self.files.cleanup)
        self.sheet = Path(self.files.name) / "review.csv"
        self.rows = []
        data = ws.pilot_inputs(ws.ZHANG)
        checks = pilot.index_by_trial(data["precheck"]["rows"])
        for trial in data["runs"]:
            row = {k: trial[k] for k in ("trial_id", "run_sha256", "operator", "block_id")}
            row.update(
                reviewer="TEST_ONLY",
                quality="PASS",
                notes="fixture only",
                evidence_sha256=checks[row["trial_id"]]["input_sha256"],
            )
            self.rows.append(row)

    def write(self, rows):
        with self.sheet.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=pilot.COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

    def test_separate_models_pair_deltas_and_missing_reviews(self):
        actual = pilot.report()
        self.assertEqual(actual, read(ws.MA / "p4-pilots.json"))
        for name, delta, passed in (("direct", 33.746172, 0), ("pad", 35.840053, 9)):
            item = actual["models"][name]
            self.assertEqual(len(item["trials"]), 12)
            self.assertEqual(sum(r["screen"] == "PASS" for r in item["trials"]), passed)
            self.assertTrue(all(r["quality"] == "NOT_ASSESSED" for r in item["trials"]))
            self.assertIsNone(item["autonomous_rate"])
            contrast = item["paired_fixed_minus_none"]["left_release"]
            self.assertEqual(contrast["help_rate_delta"], -1)
            self.assertEqual(contrast["median_paired_wall_delta_s"], delta)
            self.assertEqual(item["cells"][-1]["local_recovery"], {"UNCONFIRMED": 3})
        self.assertEqual(actual["formal_trials"], 0)

    def test_edited_published_rows_cannot_bypass_the_archive_receipt(self):
        data = ws.pilot_inputs(ws.ZHANG)
        data["runs"][0]["wall_s"] = 0.1
        with (
            patch.object(pilot, "pilot_inputs", return_value=data),
            self.assertRaisesRegex(ValueError, "REVERIFY_RAW_BUNDLE"),
        ):
            pilot.report()

    def test_checked_reviews_cannot_change_stop_or_screen_or_expose_notes(self):
        self.write(reversed(self.rows))
        result = pilot.report(direct=self.sheet)
        direct = result["models"]["direct"]
        self.assertEqual(direct["reviews_received"], 12)
        self.assertEqual(result["models"]["pad"]["reviews_received"], 0)
        self.assertIsNone(direct["autonomous_rate"])
        self.assertTrue(all(r["screen"] == "FAIL" and r["quality"] == "PASS" for r in direct["trials"]))
        self.assertNotIn("fixture only", str(result))
        self.assertNotIn("TEST_ONLY", str(result))

    def test_rejects_mixed_missing_and_duplicate_reviews(self):
        self.write(self.rows)
        with self.assertRaisesRegex(ValueError, "WRONG_BATCH_OR_TRIAL"):
            pilot.report(pad=self.sheet)
        for rows in (self.rows[:-1], self.rows + self.rows[:1]):
            self.write(rows)
            with self.assertRaisesRegex(ValueError, "INCOMPLETE_REVIEW|DUPLICATE_TRIAL"):
                pilot.report(direct=self.sheet)

    def test_rejects_wrong_digest_self_review_and_empty_decision(self):
        for field, invalid in (
            ("run_sha256", "a" * 64),
            ("operator", "other"),
            ("block_id", "P09"),
            ("evidence_sha256", "b" * 64),
            ("reviewer", "Zhang Mingbo"),
            ("reviewer", "Codex"),
            ("reviewer", "Codex-AI-diagnostic"),
            ("quality", "MAYBE"),
            ("notes", ""),
        ):
            self.write([dict(self.rows[0], **{field: invalid})] + self.rows[1:])
            with self.subTest(field=field), self.assertRaises(ValueError):
                pilot.report(direct=self.sheet)
