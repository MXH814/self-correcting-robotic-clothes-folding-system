"""Mutation tests based on the two recorded runs. No simulator or participant required."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.simulation.a3.review_live import INDEX, review
from tools.simulation.a3.verify_live import CASES, check_ids, index_rows, verify_records
from tools.simulation.a3.verify_rest import load


def recorded_cases(index):
    cases = {}
    with ZipFile(index.with_suffix(".zip")) as archive:
        for row in load(index)["rows"][:3]:
            name = row["case"]
            data = {k:json.loads(archive.read(name+"/"+k+".json"))
                    for k in ("profile","device","transport","ledger","browser")}
            # Exercise only the observer validation branch on an in-memory copy.
            data["browser"]["driver"] = "observer"
            data["browser"]["replay"]["returned"] = True
            cases[name] = dict(data, name=name, joint=True, photos=set(row["files"]))
    return cases


class JointEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = INDEX.with_name("live-1217-1ad878d.json")
        cls.cases = recorded_cases(INDEX)
        cls.rows = [verify_records(**case) for case in cls.cases.values()]
        cls.other = [verify_records(**case) for case in recorded_cases(cls.old).values()]
        cls.launch = load(INDEX)["launch"]

    def reject_changes(self, edits):
        for name, original in self.cases.items():
            for label, change in edits.items():
                with self.subTest(case=name, change=label):
                    case = deepcopy(original)
                    browser, ledger = case["browser"], case["ledger"]
                    events = ledger["events"]
                    accepted, = [e for e in events if e["event"] == "INTENT_ACCEPTED"]
                    halt = [e for e in events if e["event"] == "HALT_REQUESTED"][-1]
                    change(browser, ledger, accepted, halt)
                    with self.assertRaises(ValueError):
                        verify_records(**case)

    def test_same_revision_three_cases_and_both_full_exports(self):
        for rows, index in ((self.rows, INDEX), (self.other, self.old)):
            run = load(index)
            self.assertEqual([r["case"] for r in rows], list(CASES[:3]))
            self.assertEqual(len(index_rows(rows, run["launch"], run["launch"]["commit"])), 3)
            self.assertEqual(len(review(index.with_suffix(".zip"), run)), 8)

    def test_browser_requests(self):
        self.reject_changes({
            "wrong request": lambda b,l,a,h: b["intents"][-1].update(request_id="wrong"),
            "reused start": lambda b,l,a,h: b["intents"][-1].update(request_id=b["intents"][0]["request_id"]),
            "missing request": lambda b,l,a,h: b["intents"][-1].pop("request_id"),
            "empty request": lambda b,l,a,h: b["intents"][-1].update(request_id=""),
            "wrong task": lambda b,l,a,h: b["intents"][-1].update(task_id="other"),
            "missing task": lambda b,l,a,h: b["intents"][-1].pop("task_id"),
            "duplicate terminate": lambda b,l,a,h: b["intents"].append(b["intents"][-1]),
        })

    def test_acceptance_and_stop_events(self):
        self.reject_changes({
            "wrong accepted request": lambda b,l,a,h: a.update(request_id="wrong"),
            "wrong accepted task": lambda b,l,a,h: a.update(task_id="other"),
            "missing intent": lambda b,l,a,h: l["events"].remove(a),
            "duplicate intent": lambda b,l,a,h: l["events"].append(a),
            "wrong trigger": lambda b,l,a,h: h["details"].update(trigger_request_id="wrong"),
            "missing trigger": lambda b,l,a,h: h["details"].pop("trigger_request_id"),
            "wrong halt task": lambda b,l,a,h: h.update(task_id="other"),
            "wrong halt request": lambda b,l,a,h: h.update(request_id="other"),
            "missing halt": lambda b,l,a,h: l["events"].remove(h),
            "duplicate halt": lambda b,l,a,h: l["events"].append(h),
            "reordered intent": lambda b,l,a,h: l["events"].reverse(),
        })

    def test_final_request_in_every_view(self):
        self.reject_changes({
            "browser": lambda b,l,a,h: b["last"].update(request_id="other"),
            "browser snapshot": lambda b,l,a,h: b["views"][-1].pop("request_id"),
            "ledger": lambda b,l,a,h: l["view"].update(request_id="other"),
            "ledger task": lambda b,l,a,h: l["view"].update(task_id="other"),
            "wrong generation": lambda b,l,a,h: a.update(control_generation=0),
            "stale last stop": lambda b,l,a,h: b["views"][-1].update(stop="STOPPING"),
        })

    def test_terminal_stop_receipts(self):
        def last(ledger, name):
            return next(e for e in reversed(ledger["events"]) if e["event"] == name)

        for event in ("HALT_ACK", "REST_CONFIRMED"):
            self.reject_changes({
                event+" request": lambda b,l,a,h: last(l, event).update(request_id="wrong"),
                event+" task": lambda b,l,a,h: last(l, event).update(task_id="wrong"),
                event+" missing": lambda b,l,a,h: l["events"].remove(last(l, event)),
                event+" duplicate": lambda b,l,a,h: l["events"].append(last(l, event)),
            })

    def test_replay_has_no_gaps_or_stale_terminal_sequence(self):
        def drop_event(browser, ledger, accepted, halt):
            ledger["events"].remove(accepted)
            browser["replay"]["count"] -= 1

        self.reject_changes({
            "gap with adjusted count": drop_event,
            "duplicate sequence": lambda b,l,a,h: a.update(sequence_no=h["sequence_no"]),
            "stale browser": lambda b,l,a,h: b["last"].update(sequence_no=a["sequence_no"]),
            "stale ledger": lambda b,l,a,h: l["view"].update(sequence_no=a["sequence_no"]),
        })

    def test_no_request_reuse_across_tasks(self):
        rows = deepcopy(self.rows)
        rows[2]["request_ids"][-1] = rows[0]["request"]
        with self.assertRaisesRegex(ValueError, "cross-task request"):
            check_ids(rows)

    def test_cross_revision_splice_is_rejected(self):
        for i in range(3):
            with self.subTest(case=CASES[i]), self.assertRaisesRegex(ValueError, "mixed execution sources"):
                check_ids(self.rows[:i]+self.other[i:i+1]+self.rows[i+1:])

    def test_relabeling_entire_run_or_pinning_wrong_revision_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "legacy source revision"):
            index_rows(self.other, self.launch)
        with self.assertRaisesRegex(ValueError, "launch revision"):
            index_rows(self.rows, self.launch, load(self.old)["launch"]["commit"])
        with self.assertRaisesRegex(ValueError, "case revision"):
            index_rows(self.rows, dict(commit="e"*40))

    def test_missing_or_forged_fingerprints_even_if_identical_in_every_case(self):
        for mode in ("missing", "empty", "forged"):
            rows = deepcopy(self.rows)
            for row in rows:
                sources = row["source_sha256"]
                if mode == "missing":
                    sources.pop("a3/core/runtime.py")
                elif mode == "empty":
                    sources.clear()
                else:
                    sources["a3/core/runtime.py"] = "a"*64
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                index_rows(rows, self.launch)

    def test_new_run_binds_each_scene_and_source_to_requested_commit(self):
        rows = deepcopy(self.rows)
        commit = "d"*40
        for row in rows:
            row["commit"] = commit
        fingerprints = {path:{value} for path,value in rows[0]["source_sha256"].items()}
        with patch("tools.simulation.a3.verify_live.revision_sources", return_value=fingerprints):
            self.assertEqual(index_rows(rows, dict(commit=commit), commit), rows)
            rows[1]["commit"] = "a"*40
            with self.assertRaisesRegex(ValueError, "mixed execution revisions"):
                index_rows(rows, dict(commit=commit))
            rows[1]["commit"] = commit
            for row in rows:
                row["source_sha256"]["a3/core/runtime.py"] = "0"*64
            with self.assertRaisesRegex(ValueError, "source revision"):
                index_rows(rows, dict(commit=commit))
