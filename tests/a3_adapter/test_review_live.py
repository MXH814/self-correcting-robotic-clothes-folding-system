"""Replay the workstation measurements. None of these tests starts the simulator."""
from copy import deepcopy
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from tools.simulation.a3.review_live import INDEX, browser_excerpt, inventory, review
from tools.simulation.a3.verify_live import CASES, verify_records
from tools.simulation.a3.verify_rest import load


class WorkstationReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = load(INDEX)
        cls.zip = INDEX.with_suffix(".zip")
        with ZipFile(cls.zip) as archive:
            cls.a = {key:json.loads(archive.read("A/"+key+".json"))
                     for key in ("device","profile","transport","ledger","browser")}
        cls.frames = {f for f in cls.index["rows"][0]["files"] if f.endswith(".png")}

    def test_recompute_entire_workstation_run(self):
        rows = review(self.zip, self.index)
        self.assertEqual(tuple(r["case"] for r in rows), CASES)
        self.assertEqual([len(r["moves"]) for r in rows[:3]], [2,0,2])
        self.assertEqual([s["stop"] for s in rows].count("UNCONFIRMED"), 1)
        windows = [s for r in rows for s in r["stops"] if "samples" in s]
        self.assertEqual(len(windows), 32)
        self.assertEqual(sum(s["samples"] for s in windows), 505)

    def test_changed_measurement_is_rejected_without_hash_check(self):
        case = deepcopy(self.a)
        case["device"]["stops"][0]["rows"][-1]["left"]["q_rad_s"][0] += .001
        with self.assertRaisesRegex(ValueError, "measured speed"):
            verify_records("A", **case, photos=self.frames)

    def test_missing_camera_reference_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "camera age"):
            verify_records("A", **deepcopy(self.a), photos=set())

    def test_automatic_run_cannot_be_reported_as_joint(self):
        with self.assertRaisesRegex(ValueError, "wrong browser run"):
            verify_records("A", **deepcopy(self.a), photos=self.frames, joint=True)

    def test_observer_needs_read_only_replay_and_explicit_return(self):
        case = deepcopy(self.a)
        case["browser"]["driver"] = "observer"
        with self.assertRaisesRegex(ValueError, "missing joint interaction"):
            verify_records("A", **case, photos=self.frames, joint=True)
        case["browser"]["replay"]["returned"] = True
        case["browser"]["replay"]["read_only"] = False
        with self.assertRaisesRegex(ValueError, "identity"):
            verify_records("A", **case, photos=self.frames, joint=True)

    def test_browser_export_excludes_request_payloads(self):
        browser = deepcopy(self.a["browser"])
        browser["intents"][0].update(payload={"secret":"private"}, idempotency_key="private")
        browser["token"] = "private"
        browser["replay"]["token"] = "private"
        self.assertNotIn("private", json.dumps(browser_excerpt(browser)))

    def test_joint_inventory_is_exact_and_ordered(self):
        for batch, names in (("web", "ACB"), ("web-check", "ACB"), ("web-joint", "AC"),
                             ("web-joint", "ABC"), ("web-joint", "ACA"), ("web-joint", CASES)):
            with self.subTest(batch=batch, names=names), self.assertRaises(ValueError):
                inventory({"launch": {"batch": batch}, "rows": [{"case": n} for n in names]})

    def test_joint_archive_checks_observer_and_return_for_every_case(self):
        # Exercise the archive format only. These in-memory fixtures are never published as runs.
        index = deepcopy(self.index)
        index["launch"]["batch"] = "web-joint"
        index["rows"] = index["rows"][:3]
        for missing, expected in ((None, None), ("driver", "wrong browser run"),
                                  ("returned", "missing joint interaction"), ("read_only", "identity")):
            buffer = BytesIO()
            with ZipFile(self.zip) as source, ZipFile(buffer, "w") as target:
                for file in source.namelist():
                    if file.split("/")[0] not in CASES[:3]:
                        continue
                    raw = source.read(file)
                    if file.endswith("/browser.json"):
                        browser = json.loads(raw)
                        browser["driver"] = "observer"
                        browser["replay"]["returned"] = True
                        if file == "B/browser.json" and missing:
                            (browser if missing == "driver" else browser["replay"]).pop(missing)
                        raw = json.dumps(browser_excerpt(browser))
                    target.writestr(file, raw)
            with self.subTest(missing=missing):
                if expected:
                    with self.assertRaisesRegex(ValueError, expected):
                        review(buffer, index)
                else:
                    rows = review(buffer, index, index["launch"]["commit"])
                    self.assertEqual([r["case"] for r in rows], ["A", "C", "B"])
                    with self.assertRaisesRegex(ValueError, "launch revision"):
                        review(buffer, index, "0" * 40)
