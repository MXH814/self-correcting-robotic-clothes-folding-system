"""P1. One accepted-order log, two readers. Only the guarded path ever runs Engine."""
import argparse
import json
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from .demo import Lab, require
from .fixtures import intent
from .replay import stats

CASES = ("duplicate_start", "key_payload_conflict", "paused_after_commit",
         "terminated_then_late", "old_rest", "still_moving", "queue_not_empty",
         "ack_only", "reconnected_after_commit", "journal_failed_after_commit")


def acceptance_only(events):
    """Counterfactual recorder ONLY. No adapter, send primitive, or actuator exists here."""
    return [row["details"]["order"]["command_id"] for row in events
            if row["event"] == "ORDER_ACCEPTED"]


def exercise(case):
    require(case in CASES, "unknown fault")
    with Lab("B") as x:
        start = x.start()
        expected = 0
        if case in ("duplicate_start", "key_payload_conflict"):
            if case == "duplicate_start":
                receipt = x.submit(start)
                require(receipt["disposition"] == "DUPLICATE", "duplicate was not deduplicated")
                finding = receipt["disposition"]
            else:
                req = dict(start, payload=dict(start["payload"], prepared=False))
                finding = x.submit(req)["reason_code"]
                require(finding == "IDEMPOTENCY_CONFLICT", "payload was silently accepted")
            x.until(lambda v: len(x.a.executed) == 1)
            expected = 1
        elif case in ("paused_after_commit", "reconnected_after_commit", "journal_failed_after_commit"):
            x.until(lambda v: v["attempts"] == 1)
            require(x.record()["events"][-1]["event"] == "ORDER_ACCEPTED", "wrong injection edge")
            if case == "paused_after_commit":
                x.command("PAUSE")
                finding = x.wait("PAUSED", "CONFIRMED")["reason_code"]
                require(finding == "USER_PAUSE", finding)
            elif case == "reconnected_after_commit":
                x.a.connected = False
                x.step()
                x.a.connected = True
                x.step(5)
                v = x.view()
                finding = v["reason_code"]
                require(not v["allowed"] and v["stop"] == "UNCONFIRMED"
                        and finding == "ADAPTER_DISCONNECTED", "reconnected without a new proof")
            else:
                x.e._ledger.db.execute("PRAGMA query_only=ON")
                x.step()
                finding = x.view()["integrity"]
                require(finding == "WRITE_FAILED" and x.a.sent[-1]["operation"] == "HALT",
                        "storage loss did not fail closed")
            require(x.view()["attempts"] == 1, "attempt refunded after revocation")
        elif case == "terminated_then_late":
            x.a.auto_finish = False
            x.until(lambda v: len(x.a.executed) == 1)
            expected = 1
            old = x.a.executed[-1]
            x.command("TERMINATE")
            x.a._feedback.append(x.a.make_feedback(old, "SEGMENT_FINISHED", evidence_ref="late",
                                                   queue_empty=True, segment_active=False))
            x.wait("TERMINATED", "CONFIRMED")
            require(any(e["event"] == "OLD_GENERATION"
                        and e["details"].get("received_id") == old["command_id"]
                        for e in x.record()["events"]), "missed late result")
            finding = "OLD_GENERATION"
        else:
            x.command("PAUSE")
            x.wait("PAUSED", "CONFIRMED")
            x.a.auto_rest = case != "ack_only"
            x.a.mutate_proof = {
                "old_rest": lambda r: r.update(control_generation=r["control_generation"]-1),
                "still_moving": lambda r: r["samples"][3]["velocities"].update(joint=.02),
                "queue_not_empty": lambda r: r.update(queue_empty=False),
            }.get(case)
            x.command("ASK_HELP")
            x.wait("WAITING_ASSISTANCE", "STOPPING")
            x.step(3)
            denial = x.submit(intent(x.view(), "TAKE_CONTROL"))
            require(denial["disposition"] == "REJECTED", "early takeover")
            require(x.wait("FAILED", "UNCONFIRMED")["reason_code"] == "REST_TIMEOUT",
                    "invalid rest accepted")
            finding = {"old_rest": "OLD_GENERATION", "still_moving": "REST_MOTION",
                       "queue_not_empty": "REST_QUEUE_OR_BARRIER", "ack_only": "HALT_ACK"}[case]
            require(any(e["event"] == finding or e["details"].get("reason") == finding
                        for e in x.record()["events"]), "missing invalid proof audit")
        record = x.record()
        log = record["events"]
        accepted = acceptance_only(log)
        executed = [o["command_id"] for o in x.a.executed]
        early = any("TAKE_CONTROL" in v["allowed"] and v["stop"] != "CONFIRMED" for v in x.views)
        require(not early and len(executed) == expected and len(set(executed)) == expected
                and executed == accepted[:expected], "unexpected motion or permission")
        require(len({e["task_id"] for e in log}) == 1, "duplicate task")
        v = x.view()
        return dict(case=case, expected=expected, acceptance_only=len(accepted),
                    guarded=len(executed), early_takeover=early, state=v["state"], stop=v["stop"],
                    attempts=v["attempts"], check=finding, passed=True)


def paired_overhead(samples):
    """Time Engine's full recording operations. No motion gate is disabled."""
    measurements = defaultdict(list)
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(samples):
            # Alternate order to reduce persistent first/second position effects.
            modes = [("memory", ":memory:"), ("disk", Path(tmp) / "probe.sqlite3")]
            for mode, db in modes[::1 if i % 2 == 0 else -1]:
                with Lab(db=db) as x:
                    original = x.e._ledger.append

                    def timed(owner, view, event, now, fields, receipt=None,
                              *, original=original, mode=mode):
                        start = time.perf_counter_ns()
                        original(owner, view, event, now, fields, receipt)
                        if event in ("ORDER_ACCEPTED", "DISPATCH_PREPARED", "ORDER_SENT"):
                            measurements[mode + "_" + event.lower()].append(
                                (time.perf_counter_ns()-start)/1e6)

                    x.e._ledger.append = timed
                    x.start()
                    x.wait("COMPLETED")
                    require(len(x.a.executed) == 3, "unexpected fixture execution")
    return {key: dict(n=len(values), **stats(values)) for key, values in sorted(measurements.items())}


def run(sample_count=34):
    rows = [exercise(case) for case in CASES]
    return dict(schema="a3-p1/1", source="synthetic", evaluation_eligible=False, cases=rows,
                scope="deterministic branch coverage, no failure probabilities or SDK dispatches",
                comparator="read the identical accepted command IDs once, without any send capability",
                acceptance_only_excess=sum(r["acceptance_only"]-r["expected"] for r in rows),
                guarded_excess=sum(r["guarded"]-r["expected"] for r in rows),
                early_takeovers=sum(r["early_takeover"] for r in rows),
                timing_scope="perf_counter_ns around SQLite append including commit, paired synthetic A",
                journal_timings=paired_overhead(sample_count))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = run()
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, allow_nan=False)
        out.write("\n")
    print(report["guarded_excess"], report["acceptance_only_excess"], report["journal_timings"])
