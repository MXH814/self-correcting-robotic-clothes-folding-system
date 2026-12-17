"""T01 / T04 / T05 / T06. Every assertion observes the real core and a software sink."""
import concurrent.futures as futures
import unittest
from copy import deepcopy

from a3.core import Profile
from a3.core.demo import Lab, run_case, summary
from a3.core.fixtures import HOUSEHOLD, REVIEWER, intent


def start_request(prepared=True):
    return intent({}, "START", profile_version="shirt-1", prepared=prepared)


class StartTests(unittest.TestCase):
    def test_six_executable_stories(self):
        expected = {"A": ("COMPLETED", 3), "B": ("COMPLETED", 4),
                    "C": ("FAILED", 0), "D": ("COMPLETED", 5),
                    "E": ("COMPLETED", 5), "F": ("TERMINATED", 1)}
        for case, (state, count) in expected.items():
            with self.subTest(case=case):
                report = summary(run_case(case))
                self.assertEqual((report["state"], len(report["operations"])), (state, count))
                self.assertNotEqual(report["result"]["autonomous_success"], True)

    def test_no_task_before_atomic_acceptance(self):
        with Lab() as x:
            r = x.command("START", profile_version="shirt-1", prepared=False)
            self.assertEqual(x.submit(r)["original"]["disposition"], "REJECTED")
            self.assertIsNone(x.view()["task_id"])
            r = x.command("START", profile_version="shirt-1", prepared=True)
            self.assertEqual(x.view()["state"], "VALIDATING")
            self.assertIsNone(x.view()["task_id"])
            self.assertFalse(x.a.executed)
            x.step()
            self.assertEqual(x.submit(r)["original"]["task_id"], x.view()["task_id"])
            self.assertEqual(x.record()["events"][0]["event"], "VALIDATION_ACCEPTED")
            self.assertEqual(x.e._ledger.db.execute("SELECT COUNT(*) FROM tasks").fetchone(), (1,))

    def test_cancellation_before_or_during_validation(self):
        for ticks in (0, 1):
            with self.subTest(delay=ticks), Lab() as x:
                req = start_request()
                x.submit(req)
                x.step(ticks)
                x.command("CANCEL_START", request_id=req["request_id"])
                x.step(4)
                self.assertEqual(x.view()["state"], "READY")
                self.assertIsNone(x.view()["task_id"])
                self.assertEqual(x.submit(req)["original"]["reason_code"], "CANCELLED")
                self.assertFalse(x.a.executed)
                self.assertEqual(x.e._ledger.db.execute("SELECT COUNT(*) FROM tasks").fetchone(), (0,))

    def test_preparation_scene_checks_and_reason(self):
        for key, invalid in (("confidence", .79999), ("garment", "other"), ("goal", "bad"),
                             ("pose_valid", False), ("queue_empty", 1), ("joints_finite", False),
                             ("calibrated", False), ("inside_workspace", False),
                             ("ready", False), ("clock_domain", "unmapped"),
                             ("capture_wall_monotonic_s", 200.), ("read_sim_time_s", -1.)):
            with self.subTest(field=key), Lab() as x:
                x.a.mutate_observation = lambda o, p, k=key, v=invalid: o.update({k: v})
                request = x.command("START", profile_version="shirt-1", prepared=True)
                x.step(3)
                self.assertEqual(x.view()["state"], "READY")
                self.assertIsNone(x.view()["task_id"])
                self.assertTrue(x.submit(request)["original"]["reason_code"])
                self.assertFalse(x.a.executed)

    def test_request_scope_and_malformed_actions(self):
        with Lab() as x:
            for bad in ({"role": "HOUSEHOLD"}, REVIEWER, {}, None,
                        dict(HOUSEHOLD, session_id="\n")):
                with self.assertRaises(PermissionError):
                    x.e.submit(start_request(), bad)
            for req in (None, {}, dict(start_request(), task_id="other"),
                        dict(start_request(), schema_version="future"),
                        dict(start_request(), source="simulation"),
                        dict(start_request(), action="SET_BUDGET"),
                        dict(start_request(), role="MAINTAINER"),
                        dict(start_request(), payload={"prepared": True, "price": 0}),
                        start_request(prepared=1)):
                self.assertEqual(x.e.submit(req, x.user)["disposition"], "REJECTED")
            self.assertFalse(x.a.executed)

    def test_concurrent_retries_and_conflicting_payloads(self):
        with Lab() as x:
            r = start_request()
            with futures.ThreadPoolExecutor(max_workers=12) as pool:
                receipts = list(pool.map(lambda _: x.e.submit(r, x.user), range(60)))
            self.assertEqual(sum(row["disposition"] == "QUEUED" for row in receipts), 1)
            self.assertEqual(sum(row["disposition"] == "DUPLICATE" for row in receipts), 59)
            self.assertEqual(x.submit(dict(r, request_id="other"))["reason_code"],
                             "IDEMPOTENCY_CONFLICT")
            self.assertEqual(x.submit(dict(r, idempotency_key="other"))["reason_code"],
                             "IDEMPOTENCY_CONFLICT")
            r["payload"]["prepared"] = False
            self.assertEqual(x.submit(r)["reason_code"], "IDEMPOTENCY_CONFLICT")
            x.wait("COMPLETED", "CONFIRMED")
            self.assertEqual(len(x.a.executed), 3)
            self.assertEqual(x.e._ledger.db.execute("SELECT COUNT(*) FROM tasks").fetchone(), (1,))

    def test_only_one_of_competing_requests_can_start(self):
        with Lab() as x:
            other = dict(x.user, user_id="another-user")
            r1, r2 = start_request(), start_request()
            x.submit(r1)
            x.e.submit(r2, other)
            x.wait("RUNNING")
            self.assertEqual(x.e.submit(r2, other)["original"]["disposition"], "REJECTED")
            self.assertEqual(x.e.snapshot(other)["view"]["allowed"], [])
            self.assertIsNone(x.e.snapshot(other)["view"]["task_id"])
            with self.assertRaises(PermissionError):
                x.e.record(other, x.view()["task_id"])
            with self.assertRaises(PermissionError):
                x.e.snapshot(other, task_id=x.view()["task_id"])
            observer = dict(x.user, session_id="observer-only")
            self.assertEqual(x.e.snapshot(observer)["view"]["allowed"], [])
            self.assertEqual(x.e.submit(intent(x.view(), "PAUSE"), observer)["reason_code"],
                             "NOT_CONTROLLER")

    def test_first_proof_consumed_once_then_serialized(self):
        with Lab() as x:
            x.step(24)  # idle for more than 1 s
            x.start()
            x.wait("COMPLETED", "CONFIRMED")
            events = x.record()["events"]
            proof = events[0]["details"]["proof_id"]
            self.assertTrue(proof)
            self.assertEqual([o["proof_id"] for o in x.a.executed], [proof, None, None])
            self.assertEqual([e["event"] for e in events if e["event"] in
                              ("ORDER_ACCEPTED", "ORDER_SENT", "SEGMENT_FINISHED")],
                             ["ORDER_ACCEPTED", "ORDER_SENT", "SEGMENT_FINISHED"] * 3)
            self.assertEqual(x.a.sent[-1]["last_command_id"], x.a.executed[-1]["command_id"])


class AuthorityTests(unittest.TestCase):
    def test_priority_terminal_beats_pause_beats_result(self):
        with Lab() as x:
            x.start()
            x.until(lambda v: x.e._rt.accepted is not None)
            pause = intent(x.view(), "PAUSE")
            x.submit(pause)
            x.submit(intent(x.view(), "TERMINATE"))
            x.step()
            x.wait("TERMINATED", "CONFIRMED")
            self.assertEqual(x.submit(pause)["original"]["disposition"], "REJECTED")
            self.assertFalse(x.a.executed)

    def test_revoked_between_commit_and_send_attempt_persists(self):
        with Lab("B") as x:
            x.start()
            x.until(lambda v: v["attempts"] == 1)
            committed = x.record()["events"][-1]["details"]["order"]
            self.assertFalse(x.a.executed)
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            self.assertEqual(x.view()["attempts"], 1)
            consumed = x.view()["elapsed_active_sim_s"]
            self.assertGreater(consumed, 0)
            x.a.send(deepcopy(committed))
            self.assertEqual(x.a.rejected, ["OLD_GENERATION"])
            self.assertFalse(x.a.executed)
            x.command("RESUME")
            x.wait("RECOVERING")
            x.wait("COMPLETED", "CONFIRMED")
            self.assertEqual([o["attempt"] for o in x.a.executed if "attempt" in o], [2])
            self.assertEqual(x.view()["remaining"]["attempts"], 1)
            self.assertGreater(x.view()["elapsed_active_sim_s"], consumed)

    def test_termination_cannot_leave_an_unfinished_recovery_pending(self):
        with Lab("B") as x:
            x.start()
            x.until(lambda v: v["reason_code"] == "HOLD_CHECK_PENDING")
            x.command("TERMINATE")
            x.wait("TERMINATED", "CONFIRMED")
            self.assertEqual(x.view()["result"]["local_recovery"], "UNCONFIRMED")
            self.assertEqual(x.record()["view"]["result"]["local_recovery"], "UNCONFIRMED")

    def test_saved_recovery_rechecks_without_extra_retry_after_hold(self):
        with Lab("B") as x:
            x.start()
            x.until(lambda v: v["reason_code"] == "HOLD_CHECK_PENDING")
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            x.command("RESUME")
            x.wait("RECOVERING")
            x.wait("COMPLETED")
            self.assertEqual(x.view()["attempts"], 1)
            self.assertEqual(x.view()["result"]["local_recovery"], "HELD")

    def test_budget_does_not_reset_on_repeated_pause(self):
        with Lab("B") as x:
            x.start()
            for attempt in range(1, 4):
                x.until(lambda v, n=attempt: v["attempts"] == n)
                x.command("PAUSE")
                x.wait("PAUSED", "CONFIRMED")
                x.command("RESUME")
            v = x.wait("WAITING_ASSISTANCE", "CONFIRMED")
            self.assertEqual(v["reason_code"], "NO_RECOVERY_AVAILABLE")
            self.assertFalse(x.a.executed)
            self.assertEqual(v["remaining"]["attempts"], 0)

    def test_refreshed_alert_must_be_new_and_still_supported(self):
        for fault in ("cleared", "changed-phase", "invalid-ref", "repeated"):
            with self.subTest(fault=fault), Lab("B") as x:
                def mutate(o, p, fault=fault):
                    if p != "PREFLIGHT":
                        return
                    if fault == "cleared":
                        o["embedding"] = [.0]
                    if fault == "changed-phase":
                        o["phase"] = "RIGHT_SLEEVE_HOLD"
                    if fault == "invalid-ref":
                        o["proposal"]["observation_id"] = "previous"
                    if fault == "repeated":
                        o["observation_id"] = "obs-2"
                x.a.mutate_observation = mutate
                x.start()
                v = x.wait("WAITING_ASSISTANCE")
                self.assertEqual(v["attempts"], 0)
                self.assertFalse(x.a.executed)

    def test_conflict_and_missing_hold_do_not_allow_continuation(self):
        for fault in ("geometry", "missing", "wrong-id", "conflict", "late-conflict"):
            with self.subTest(fault=fault), Lab("B") as x:
                def mutate(o, p, fault=fault):
                    if fault == "late-conflict" and p == "MONITOR" and "hold" in o:
                        o["embedding"] = [.99]
                    if p != "VERIFY":
                        return
                    if fault == "geometry":
                        o["hold"]["source"] = "geometry_diagnostic"
                    if fault == "missing":
                        o.pop("hold")
                    if fault == "wrong-id":
                        o["hold"]["observation_id"] = "previous"
                    if fault == "conflict":
                        o["embedding"] = [.99]
                x.a.mutate_observation = mutate
                x.start()
                v = x.wait("WAITING_ASSISTANCE", "CONFIRMED")
                self.assertEqual(v["reason_code"], "UNDECLARED_HOLD_SOURCE" if fault == "geometry"
                                 else "CONFLICT_OR_HOLD_UNCONFIRMED")
                self.assertEqual([o["operation"] for o in x.a.executed], ["RECOVERY"])

    def test_malformed_or_mismatched_candidate_never_counts(self):
        for key, value in (("bounds_checked", 1), ("path_checked", False),
                           ("profile_version", "changed"), ("max_wall_s", 0),
                           ("duration_sim_s", float("nan")), ("duration_sim_s", 1.01),
                           ("preconditions_met", False), ("proposal_ref", "")):
            with self.subTest(field=key), Lab("B") as x:
                x.a.mutate_observation = lambda o, p, k=key, v=value: o["proposal"].update({k: v})
                x.start()
                v = x.wait("WAITING_ASSISTANCE")
                self.assertEqual(v["reason_code"], "INVALID_PROPOSAL")
                self.assertFalse(x.a.executed)
                self.assertEqual(v["attempts"], 0)
        with Lab("B", profile=Profile(recovery=False)) as x:
            x.start()
            self.assertEqual(x.wait("WAITING_ASSISTANCE")["reason_code"], "NO_RECOVERY_AVAILABLE")
            self.assertFalse(x.a.executed)

    def test_stage_and_clear_window_on_partial_resume(self):
        with Lab() as x:
            x.start()
            x.until(lambda v: v["stage"] == "RIGHT")
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            owner = x.view()["task_id"]
            x.a.mutate_observation = lambda o, p: o.update(stage="LEFT", phase="LEFT_SLEEVE_HOLD")
            x.command("RESUME")
            v = x.wait("PAUSED")
            self.assertEqual(v["reason_code"], "STAGE_MISMATCH")
            self.assertEqual(v["authority"], "NONE")
            x.a.mutate_observation = None
            x.command("RESUME")
            x.wait("COMPLETED")
            self.assertEqual(x.view()["task_id"], owner)
            self.assertEqual([o["stage"] for o in x.a.executed], ["LEFT", "RIGHT", "FINISH"])

    def test_manual_renewal_and_new_post_adjustment_proof(self):
        with Lab() as x:
            x.start()
            x.help()
            x.command("TAKE_CONTROL")
            x.step(45)
            self.assertEqual(x.view()["authority"], "MANUAL")
            self.assertEqual(x.submit(intent(x.view(), "ADJUST", adjustment_id="move-anywhere"))
                             ["reason_code"], "UNSUPPORTED_ADJUSTMENT")
            x.command("ADJUST", adjustment_id="realign")
            self.assertNotIn("ADJUST", x.view()["allowed"])
            x.until(lambda v: x.a.adjustments == 1)
            x.command("RETURN")
            x.wait("RUNNING")
            last = [o for o in x.a.sent if o["operation"] == "HALT"][-1]
            self.assertEqual(last["last_command_id"], x.a.executed[-1]["command_id"])
            self.assertEqual(x.view()["last_confirmed_at"], last["accepted_at"] + .1)
            self.assertTrue(x.view()["result"]["manual"])

    def test_false_goal_and_partial_windows_cannot_complete(self):
        with Lab() as x:
            def mutate(o, p):
                if o["goal_visible"] and x.a.frames in (18, 20):
                    o["iou"] = .849
            x.a.mutate_observation = mutate
            x.start()
            x.until(lambda v: x.a.frames == 20)
            self.assertEqual(x.view()["state"], "RUNNING")
            x.wait("COMPLETED")
            self.assertGreaterEqual(x.a.frames, 31)
            self.assertEqual(len(x.a.executed), 3)
