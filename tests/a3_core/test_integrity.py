"""Persistence and ownership tests. All file-backed tests use private temporary paths."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from a3.core import Engine, Profile
from a3.core.demo import Lab
from a3.core.fixtures import FakeAdapter, FakeClock, HOUSEHOLD, REVIEWER, intent
from a3.core.ledger import read_record
from a3.core.state import Budget


class IntegrityTests(unittest.TestCase):
    def test_actual_process_death_after_persist_before_send(self):
        # Bypass close() in an isolated child so SQLite must actually recover.
        code = """
import json, os, sys
from a3.core.demo import Lab
x = Lab('B', db=sys.argv[1])
req = x.start()
x.until(lambda v: v['attempts'] == 1)
assert not x.a.executed
print(json.dumps([req, x.view()['task_id']]), flush=True)
os._exit(23)
"""
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "crash.sqlite3"
            child = subprocess.run([sys.executable, "-c", code, str(db)], capture_output=True,
                                   cwd=Path(__file__).resolve().parents[2], text=True, timeout=30)
            self.assertEqual(child.returncode, 23, child.stderr)
            req, task = json.loads(child.stdout)
            for _ in range(2):
                with Lab(db=db) as x:
                    record = x.e.record(x.user, task)
                    self.assertEqual(record["result"]["outcome"], "FAILED")
                    self.assertEqual(record["result"]["terminal_reason"], "PROCESS_INTERRUPTED")
                    self.assertEqual(record["view"]["integrity"], "INTERRUPTED")
                    self.assertEqual(record["view"]["attempts"], 1)
                    self.assertEqual(record["view"]["stop"], "UNCONFIRMED")
                    self.assertEqual(sum(e["event"] == "INTERRUPTED" for e in record["events"]), 1)
                    self.assertEqual(x.submit(req)["original"]["task_id"], task)
                    self.assertFalse(x.a.executed)
                    self.assertEqual([o["operation"] for o in x.a.sent], ["HALT"])
            self.assertEqual(read_record(db, HOUSEHOLD["user_id"], task), record)
            with self.assertRaises(PermissionError):
                read_record(db, "unrelated", task)

    def test_refuse_second_writer_and_reconcile_queued_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "held.sqlite3"
            with Lab(db=db) as x:
                with self.assertRaises(sqlite3.OperationalError):
                    Engine(FakeAdapter(x.clock), db=db, clock=x.clock)
                req = intent({}, "START", profile_version="shirt-1", prepared=True)
                x.submit(req)
            with Lab(db=db) as x:
                self.assertEqual(x.submit(req)["original"]["reason_code"], "PROCESS_INTERRUPTED")
                self.assertFalse(x.a.executed)

    def test_actual_sql_failure_never_authorizes_or_claims_success(self):
        for moment in ("before_task", "on_accept", "on_completion", "after_terminal"):
            with self.subTest(moment=moment), Lab() as x:
                if moment != "before_task":
                    x.start()
                if moment == "on_completion":
                    x.until(lambda v: v["pending_stop"])
                if moment == "after_terminal":
                    x.wait("COMPLETED")
                # An actual read-only database error, no bypass of Engine's event path.
                x.e._ledger.db.execute("PRAGMA query_only=ON")
                if moment in ("before_task", "after_terminal"):
                    r = x.submit(intent({}, "START", profile_version="shirt-1", prepared=True))
                    self.assertEqual(r["reason_code"], "LOG_WRITE_FAILED")
                x.step(4)
                v = x.view()
                self.assertEqual(v["integrity"], "WRITE_FAILED")
                self.assertEqual(v["allowed"], [])
                self.assertEqual(v["stop"], "UNCONFIRMED")
                self.assertEqual(x.a.sent[-1]["operation"], "HALT")
                if moment in ("on_accept", "before_task"):
                    self.assertFalse(x.a.executed)
                self.assertEqual(v["state"], {"before_task": "READY",
                                               "after_terminal": "COMPLETED"}.get(moment, "FAILED"))

    def test_immutable_terminal_and_new_review_of_archived_task(self):
        with Lab() as x:
            x.start()
            task = x.wait("COMPLETED")["task_id"]
            first = x.record()
            self.assertEqual(first["view"]["allowed"], [])
            self.assertEqual(first["source"], "replay")
            with self.assertRaises(sqlite3.IntegrityError), x.e._ledger.db:
                x.e._ledger.db.execute("UPDATE tasks SET terminal='FAILED' WHERE task=?", (task,))
            x.start()
            before = x.view()
            args = dict(quality="FAIL", reason="SLEEVE", evidence_ref="review:1")
            with self.assertRaises(PermissionError):
                x.e.append_evaluation(x.user, task, **args)
            with self.assertRaises(ValueError):
                x.e.append_evaluation(REVIEWER, before["task_id"], **args)
            x.e.append_evaluation(REVIEWER, task, **args)
            after = x.e.record(x.user, task)
            self.assertEqual(after["events"][:-1], first["events"])
            self.assertEqual(after["events"][-1]["event"], "EVALUATION")
            self.assertEqual(after["result"]["quality"], "FAIL")
            self.assertEqual(after["result"]["outcome"], "COMPLETED")
            self.assertFalse(after["result"]["autonomous_success"])
            self.assertEqual(x.view(), before)

    def test_assisted_or_terminated_pass_is_never_autonomous_success(self):
        with Lab() as x:
            x.start()
            x.help()
            x.command("TERMINATE")
            task = x.wait("TERMINATED", "CONFIRMED")["task_id"]
            x.e.append_evaluation(REVIEWER, task, quality="PASS", reason="MEASURED",
                                  evidence_ref="review:2")
            result = x.record()["result"]
            self.assertFalse(result["autonomous_success"])
            self.assertEqual(result["outcome"], "TERMINATED")
            self.assertEqual(result["quality"], "PASS")
            self.assertEqual(result, x.view()["result"])

    def test_cursor_reset_and_read_only_replay(self):
        with Lab() as x:
            x.start()
            snap = x.e.snapshot(x.user)
            x.step(4)
            delta = x.e.snapshot(x.user, after=snap["cursor"])
            self.assertFalse(delta["reset"])
            self.assertTrue(delta["events"])
            self.assertEqual(delta["events"] + [], x.e.snapshot(x.user)["events"][len(snap["events"]):])
            empty = x.e.snapshot(x.user, after=delta["cursor"])
            self.assertEqual(empty["events"], [])
            self.assertTrue(x.e.snapshot(x.user, after=99999)["reset"])
            for invalid in (True, -1, 2**63, .2, "0"):
                with self.assertRaises(ValueError):
                    x.e.snapshot(x.user, after=invalid)
            old = len(x.a.sent)
            first = x.record()
            first["view"]["state"] = "FORGED"
            self.assertEqual(x.record()["view"]["state"], "RUNNING")
            self.assertEqual(len(x.a.sent), old)

    def test_budget_reservations_and_expiry(self):
        profile = Profile(hourly_usd=360., cap_usd=.25)
        budget = Budget(profile)
        budget.start = 0
        self.assertTrue(budget.reserve("A", 1., .5))
        self.assertFalse(budget.reserve("A", .1, .5))
        self.assertFalse(budget.reserve("B", 1.1, .5))
        self.assertTrue(budget.release("A"))
        self.assertFalse(budget.release("A"))
        self.assertTrue(budget.reserve("B", 1.1, .5))
        budget.finish(3.)
        self.assertAlmostEqual(budget.cost(99.), .30)
        with Lab(profile=Profile(hourly_usd=3600., cap_usd=.25)) as x:
            x.start()
            self.assertEqual(x.wait("FAILED")["reason_code"], "COST_RESERVATION_FAILED")
            self.assertFalse(x.a.executed)
        with Lab(profile=Profile(max_active_s=.45)) as x:
            x.start()
            self.assertEqual(x.wait("FAILED")["reason_code"], "TIME_EXHAUSTED")
            self.assertFalse(x.a.executed)


class LossTests(unittest.TestCase):
    def test_ui_lease_history_cannot_keep_controller_alive(self):
        with Lab() as x:
            x.start()
            task = x.view()["task_id"]
            x.a.auto_observation = False
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            old = x.user
            for _ in range(105):
                x.clock.advance(.05)
                x.e.tick()
                x.e.record(dict(old, session_id="reader"), task)
            with self.assertRaises(PermissionError):
                x.e.snapshot(old)
            x.user = dict(old, session_id="new-session")
            self.assertFalse(x.e.heartbeat(x.user)["ok"])
            self.assertEqual(x.view()["allowed"], [])
            x.e.bind(x.user, task)
            self.assertEqual(x.view()["state"], "PAUSED")
            self.assertFalse(x.a.executed)
            x.a.auto_observation = True
            x.command("RESUME")
            x.wait("COMPLETED")

    def test_disconnect_requires_reattachment_and_explicit_resume_or_takeover(self):
        for state, target in (("RUNNING", "PAUSED"), ("RECOVERING", "PAUSED"),
                              ("ASSISTING", "WAITING_ASSISTANCE"), ("VALIDATING", "PAUSED")):
            with self.subTest(state=state), Lab("B" if state == "RECOVERING" else "A") as x:
                x.start()
                if state == "RECOVERING":
                    x.wait("RECOVERING")
                if state == "ASSISTING":
                    x.help()
                    x.command("TAKE_CONTROL")
                if state == "VALIDATING":
                    x.command("PAUSE")
                    x.wait("PAUSED", "CONFIRMED")
                    x.command("RESUME")
                task = x.view()["task_id"]
                x.e.disconnect(x.user)
                x.user = dict(x.user, session_id="new")
                x.wait(target, "CONFIRMED")
                self.assertFalse(x.view()["allowed"])
                x.e.bind(x.user, task)
                x.step(6)
                self.assertEqual(x.view()["state"], target)
                self.assertFalse(x.a.executed)

    def test_device_loss_applies_even_when_terminal(self):
        for state in ("RUNNING", "RECOVERING", "PAUSED", "WAITING_ASSISTANCE",
                      "ASSISTING", "COMPLETED", "TERMINATED"):
            with self.subTest(state=state), Lab("B" if state == "RECOVERING" else "A") as x:
                x.start()
                if state == "RECOVERING":
                    x.wait("RECOVERING", "CONFIRMED")
                if state == "PAUSED":
                    x.command("PAUSE")
                if state in ("WAITING_ASSISTANCE", "ASSISTING"):
                    x.help()
                    if state == "ASSISTING":
                        x.command("TAKE_CONTROL")
                if state == "TERMINATED":
                    x.command("TERMINATE")
                x.wait(state, "CONFIRMED")
                x.a.connected = False
                x.step(23)
                expected = state if state in ("TERMINATED", "COMPLETED") else "FAILED"
                self.assertEqual(x.view()["state"], expected)
                x.a.connected = True
                x.step(5)
                self.assertEqual(x.view()["stop"], "UNCONFIRMED")
                self.assertEqual(x.view()["allowed"], [])
                before = len(x.a.executed)
                x.e.recover_device()
                x.wait(expected, "CONFIRMED")
                self.assertEqual(x.view()["allowed"], ["START"])
                self.assertEqual(len(x.a.executed), before)

    def test_halt_ack_old_proof_queue_motion_duration_and_timeout(self):
        mutations = [
            lambda r: r.update(queue_empty=False),
            lambda r: r.update(segment_active=True),
            lambda r: r.update(control_generation=r["control_generation"]-1),
            lambda r: r.update(last_command_id="wrong"),
            lambda r: r.update(barrier_installed=False),
            lambda r: r.update(stop_request_id="other"),
            lambda r: r.update(clock_domain="untrusted"),
            lambda r: r["samples"].pop(),
            lambda r: r["samples"][1].update(wall_s=r["samples"][0]["wall_s"]),
            lambda r: r["samples"][-1].update(wall_s=r["samples"][0]["wall_s"]+.099),
            lambda r: r["samples"][0]["velocities"].pop("gripper"),
            lambda r: r["samples"][2]["velocities"].update(joint=.01001),
            lambda r: r["samples"][3]["velocities"].update(gripper=-.00501),
            lambda r: r["samples"][4]["velocities"].update(joint=float("nan")),
        ]
        for i, mutation in enumerate(mutations):
            with self.subTest(index=i), Lab() as x:
                x.start()
                x.a.mutate_proof = mutation
                x.command("PAUSE")
                pending = x.wait("PAUSED", "STOPPING")
                self.assertEqual(pending["allowed"], ["TERMINATE"])
                v = x.wait("FAILED", "UNCONFIRMED")
                self.assertEqual(v["reason_code"], "REST_TIMEOUT")
                self.assertFalse(x.a.executed)
                self.assertFalse(v["allowed"])

    def test_active_time_includes_residual_motion_but_not_manual_adjustment(self):
        with Lab() as x:
            x.start()
            x.a.auto_rest = False
            x.command("TERMINATE")
            initial = x.view()["elapsed_active_sim_s"]
            previously_unreported = x.a._sim - x.e._rt.t.last_sim_s
            x.a._sim += .35
            x.step()
            self.assertAlmostEqual(x.view()["elapsed_active_sim_s"] - initial,
                                   previously_unreported + .35)
            x.step(21)
            self.assertEqual(x.view()["state"], "TERMINATED")
            self.assertEqual(x.view()["stop"], "UNCONFIRMED")
        with Lab() as x:
            x.start()
            x.help()
            used = x.view()["elapsed_active_sim_s"]
            x.adjust()
            self.assertEqual(x.view()["elapsed_active_sim_s"], used)
