"""Mutation tests on recorded runs. No simulator or participant required."""
from copy import deepcopy
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.simulation.a3.review_live import INDEX, review
from tools.simulation.a3.verify_live import CASES, check_ids, index_rows, verify_records
from tools.simulation.a3.verify_rest import load


def recorded_cases(index, joint=True):
    cases = {}
    with ZipFile(index.with_suffix(".zip")) as archive:
        rows = load(index)["rows"]
        for row in (rows[:3] if joint else rows):
            name = row["case"]
            data = {k:json.loads(archive.read(name+"/"+k+".json"))
                    for k in ("profile","device","transport","ledger","browser")}
            # Exercise only the observer validation branch on an in-memory copy.
            if joint:
                data["browser"]["driver"] = "observer"
                data["browser"]["replay"]["returned"] = True
            cases[name] = dict(data, name=name, joint=joint, photos=set(row["files"]))
    return cases


class StopAndResultEvidence(unittest.TestCase):
    indexes = [INDEX.with_name("live-1217-"+rev+".json") for rev in ("1ad878d","c350396","bf17687")]

    def test_every_delivered_halt_requires_one_real_receipt(self):
        total = 0
        for index in self.indexes:
            for name, case in recorded_cases(index, joint=False).items():
                baseline = verify_records(**case)
                trace = case["transport"]["trace"]
                positions = [i for i,r in enumerate(trace) if r.get("message", {}).get("event") == "HALT_ACK"]
                self.assertEqual(len(positions), len(baseline["stops"]))
                total += len(positions)
                for i in positions:
                    for change in ("missing", "duplicate", "wrong stop"):
                        with self.subTest(run=index.stem, case=name, receipt=i, change=change):
                            altered = deepcopy(trace)
                            if change == "missing":
                                altered.pop(i)
                            elif change == "duplicate":
                                # Preserve sequence order so uniqueness has to be checked
                                # against HALT itself, not just the feedback sequence.
                                altered.insert(i, deepcopy(altered[i]))
                                for packet in altered[i+1:]:
                                    if "message" in packet:
                                        packet["message"]["sequence_no"] += 1
                            else:
                                altered[i]["message"]["stop_request_id"] = "wrong"
                            copy = dict(case, transport=dict(case["transport"], trace=altered))
                            with self.assertRaises(ValueError):
                                verify_records(**copy)
        self.assertEqual(total, 99)

    def test_observed_termination_ack_identity_and_time(self):
        for index in self.indexes:
            for name, case in recorded_cases(index).items():
                verify_records(**case)
                trace = case["transport"]["trace"]
                receipt = next(p for p in reversed(trace) if p.get("message", {}).get("event") == "HALT_ACK")
                position = trace.index(receipt)
                events = case["ledger"]["events"]
                logged = next(e for e in reversed(events) if e["event"] == "HALT_ACK")
                confirmed = next(e for e in reversed(events) if e["event"] == "REST_CONFIRMED")
                halt = case["device"]["stops"][-1]["order"]
                if index == self.indexes[-1] and name == "A":
                    self.assertEqual((receipt["message"]["sequence_no"], logged["sequence_no"]), (73, 40))
                mutations = {
                    "session": lambda p: p["message"].update(device_session="other"),
                    "task": lambda p: p["message"].update(task_id=None),
                    "generation": lambda p: p["message"].update(control_generation=1),
                    "command": lambda p: p["message"].update(command_id="other"),
                    "stop": lambda p: p["message"].update(stop_request_id="other"),
                    "missing stop": lambda p: p["message"].pop("stop_request_id"),
                    "no timestamp": lambda p: p.pop("received"),
                    "before HALT": lambda p: p.update(received=halt["accepted_at"]-.001),
                    "after entry": lambda p: p.update(received=logged["wall_monotonic_s"]+.00001),
                    "after rest": lambda p: p.update(received=confirmed["wall_monotonic_s"]+.001),
                }
                with self.subTest(run=index.stem, case=name, change="remove entire message"):
                    without = [p for p in trace if p is not receipt]
                    with self.assertRaisesRegex(ValueError, "HALT_ACK"):
                        verify_records(**dict(case, transport=dict(case["transport"], trace=without)))
                for change, edit in mutations.items():
                    with self.subTest(run=index.stem, case=name, change=change):
                        changed = list(trace)
                        changed[position] = deepcopy(receipt)
                        edit(changed[position])
                        with self.assertRaises(ValueError):
                            verify_records(**dict(case, transport=dict(case["transport"], trace=changed)))

    def test_stop_receipts_keep_wire_order_even_in_one_poll(self):
        case = recorded_cases(self.indexes[-1])["A"]
        packets = [p for p in case["transport"]["trace"] if "message" in p]
        ack = next(p for p in reversed(packets) if p["message"]["event"] == "HALT_ACK")
        proof = next(p for p in reversed(packets) if p["message"]["event"] == "REST_SAMPLES")
        logged = next(e for e in reversed(case["ledger"]["events"]) if e["event"] == "HALT_ACK")
        # A single poll may collect both messages before the first log entry.
        logged["wall_monotonic_s"] = proof["received"]
        verify_records(**case)
        # Keep timestamps and sequence numbers ordered, but swap the payloads.
        ack["message"], proof["message"] = proof["message"], ack["message"]
        for key in ("sequence_no", "device_sim_s"):
            ack["message"][key], proof["message"][key] = proof["message"][key], ack["message"][key]
        with self.assertRaisesRegex(ValueError, "HALT_ACK"):
            verify_records(**case)

    def test_three_views_cannot_jointly_claim_a_success_or_omit_a_result_field(self):
        for field, edit in (
            ("source", lambda v: v.update(source="synthetic")),
            ("eligible", lambda v: v.update(evaluation_eligible=True)),
            ("success", lambda v: v["result"].update(autonomous_success=True)),
            ("incomplete", lambda v: v["result"].pop("local_recovery")),
        ):
            with self.subTest(field=field):
                case = recorded_cases(self.indexes[-1])["A"]
                browser = case["browser"]
                for view in (browser["views"][-1], browser["last"], case["ledger"]["view"]):
                    edit(view)
                with self.assertRaisesRegex(ValueError, "terminal"):
                    verify_records(**case)

    def test_archive_rejects_each_contradictory_terminal_view(self):
        index = self.indexes[-1]
        for target, filename, view in (
            ("frame", "A/browser.json", lambda data: data["views"][-1]),
            ("last", "A/browser.json", lambda data: data["last"]),
            ("ledger", "A/ledger.json", lambda data: data["view"]),
        ):
            for field, edit in (
                ("source", lambda v: v.update(source="synthetic")),
                ("eligible", lambda v: v.update(evaluation_eligible=True)),
                ("success", lambda v: v["result"].update(autonomous_success=True)),
            ):
                with self.subTest(view=target, field=field):
                    changed = BytesIO()
                    with ZipFile(index.with_suffix(".zip")) as src, ZipFile(changed, "w") as dst:
                        for path in src.namelist():
                            raw = src.read(path)
                            if path == filename:
                                data = json.loads(raw)
                                edit(view(data))
                                raw = json.dumps(data).encode()
                            dst.writestr(path, raw)
                    changed.seek(0)
                    with self.assertRaisesRegex(ValueError, "terminal (source|result|view)"):
                        review(changed, load(index))

    def test_full_result_and_strict_booleans_including_failed_tasks(self):
        for name, case in recorded_cases(self.indexes[-1], joint=False).items():
            for change, edit in (
                ("recovery", lambda v: v["result"].update(local_recovery="other")),
                ("help", lambda v: v["result"].update(help_requested=not v["result"]["help_requested"])),
                ("omitted reason", lambda v: v["result"].pop("quality_reason")),
                ("omitted eligibility", lambda v: v.pop("evaluation_eligible")),
                ("numeric eligibility", lambda v: v.update(evaluation_eligible=0)),
                ("numeric success", lambda v: v["result"].update(autonomous_success=0)),
            ):
                with self.subTest(case=name, change=change):
                    browser = deepcopy(case["browser"])
                    edit(browser["views"][-1])
                    with self.assertRaisesRegex(ValueError, "terminal"):
                        verify_records(**dict(case, browser=browser))

    def test_matching_terminal_help_flags_must_agree_with_events(self):
        for name, case in recorded_cases(self.indexes[-1], joint=False).items():
            with self.subTest(case=name):
                verify_records(**case)
                browser = case["browser"]
                for view in (browser["views"][-1], browser["last"], case["ledger"]["view"]):
                    view["result"]["help_requested"] = not view["result"]["help_requested"]
                with self.assertRaisesRegex(ValueError, "terminal assistance"):
                    verify_records(**case)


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

    def test_joint_waiting_frame_must_match_a_confirmed_assistance_stop(self):
        def waiting(browser):
            return next(v for v in browser["views"]
                        if v["state"] == "WAITING_ASSISTANCE" and v["stop"] == "CONFIRMED")

        def change_rest(browser, ledger, accepted, halt):
            event = next(e for e in ledger["events"]
                         if e["state"] == "WAITING_ASSISTANCE" and e["event"] == "REST_CONFIRMED")
            event["state"] = "RUNNING"

        self.reject_changes({
            "wrong waiting request": lambda b,l,a,h: waiting(b).update(request_id=a["request_id"]),
            "wrong generation": lambda b,l,a,h: waiting(b).update(control_generation=a["control_generation"]),
            "before rest": lambda b,l,a,h: waiting(b).update(sequence_no=waiting(b)["sequence_no"]-1),
            "after termination": lambda b,l,a,h: waiting(b).update(sequence_no=b["last"]["sequence_no"]),
            "wrong rest state": change_rest,
            "denied help": lambda b,l,a,h: waiting(b)["result"].update(help_requested=False),
            "wrong attempt count": lambda b,l,a,h: waiting(b).update(attempts=2),
            "wrong terminal attempts": lambda b,l,a,h: l["view"].update(attempts=2),
            "quality without review": lambda b,l,a,h: waiting(b)["result"].update(quality="PASS"),
        })

    def test_recorded_joint_results_and_repeated_waiting_frames(self):
        root = INDEX.parent / "joint-66151f2"
        index = load(root / "index.json")
        self.assertEqual([r["case"] for r in index["rows"]], ["A", "C", "B"])
        with ZipFile(root / "records.zip") as archive:
            for row in index["rows"]:
                name = row["case"]
                data = {k: json.loads(archive.read(f"{name}/{k}.json"))
                        for k in ("profile", "device", "transport", "ledger", "browser")}
                with self.subTest(case=name):
                    photos = {k for k in row["files"] if k.endswith(".png")}
                    actual = verify_records(name, **data, photos=photos, joint=True)
                    self.assertEqual(actual, {k: v for k, v in row.items() if k != "files"})
                    # C legitimately observes the same waiting state twice. A second
                    # matching frame must not conceal a contradictory first one.
                    seen = [v for v in data["browser"]["views"] if v["state"] == "WAITING_ASSISTANCE"]
                    seen[0]["result"]["quality"] = "PASS"
                    with self.assertRaisesRegex(ValueError, "joint assistance result"):
                        verify_records(name, **data, photos=photos, joint=True)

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
