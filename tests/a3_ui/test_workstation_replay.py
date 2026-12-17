"""Check household requests against the published automatic left-sleeve run."""
import json
import unittest
from zipfile import ZipFile

from tools.simulation.a3.review_live import INDEX, review
from tools.simulation.a3.verify_rest import load


class WorkstationReplay(unittest.TestCase):
    def test_start_and_terminate_match_same_task(self):
        archive = INDEX.with_suffix(".zip")
        # First verify the complete workstation archive against the recorded index.
        rows = review(archive, load(INDEX))
        request_ids = set()
        with ZipFile(archive) as data:
            for row in rows[:3]:
                name = row["case"]
                with self.subTest(case=name):
                    browser = json.loads(data.read(name + "/browser.json"))
                    ledger = json.loads(data.read(name + "/ledger.json"))
                    events = [e for e in ledger["events"] if e["task_id"] == row["task"]]
                    self.assertEqual([e["sequence_no"] for e in events],
                                     list(range(1, browser["replay"]["count"] + 1)))
                    start, end = browser["intents"]
                    self.assertEqual((start["action"], end["action"]), ("START", "TERMINATE"))
                    for intent in (start, end):
                        rid = intent["request_id"]
                        self.assertTrue(rid)
                        self.assertNotIn(rid, request_ids)
                        request_ids.add(rid)
                    self.assertEqual(events[0]["event"], "VALIDATION_ACCEPTED")
                    self.assertEqual(events[0]["request_id"], start["request_id"])
                    self.assertEqual(events[-5]["state"], "WAITING_ASSISTANCE")
                    self.assertEqual(events[-5]["stop"], "CONFIRMED")
                    tail = events[-4:]
                    self.assertEqual([e["event"] for e in tail],
                                     ["HALT_REQUESTED", "INTENT_ACCEPTED", "HALT_ACK", "REST_CONFIRMED"])
                    self.assertEqual(tail[1]["details"]["action"], "TERMINATE")
                    self.assertEqual({e["request_id"] for e in tail}, {end["request_id"]})
                    self.assertEqual(tail[-1]["details"]["evidence"]["stop_request_id"],
                                     row["stops"][-1]["request"])
                    for field in ("state", "stop", "control_generation"):
                        self.assertEqual(tail[-1][field], browser["last"][field])
                    self.assertEqual(browser["last"]["result"], ledger["view"]["result"])
        self.assertEqual(len(request_ids), 6)
