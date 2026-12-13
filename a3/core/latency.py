"""T18 component timing. Real monotonic clock and worker, no GPU, network or UI."""
import argparse
import csv
import json
import platform
import sqlite3
import time
from collections import Counter
from dataclasses import replace
from functools import partial
from pathlib import Path

from .demo import require
from .detectors import fixture_detector
from .engine import Engine
from .fixtures import FakeAdapter, HOUSEHOLD, intent
from .isolated import STOP_AFTER_S
from .replay import stats


def measure(events, case, run_number, isolate=False):
    """Join by decision ID, counting a timeout only once even if its worker returns."""
    decisions, stop_times, starts = {}, [], {}
    for row in events:
        event, d = row["event"], row["details"]
        key = d.get("decision_id")
        now = row["wall_monotonic_s"]
        if event == "DECISION_STARTED":
            require(key not in decisions, "reused decision")
            decisions[key] = dict(run=run_number, case=case, sequence_no=row["sequence_no"],
                                  started=now, status="INCOMPLETE", age_entry_ms=None,
                                  age_dispatch_ms=None, elapsed_ms=None, worker_deadline_ms=None)
            if isolate:
                decisions[key]["worker_exit_ms"] = None
        if event == "DECISION_TIMEOUT":
            decisions[key]["worker_deadline_ms"] = round(d["elapsed_s"]*1000, 4)
            if isolate and d.get("worker_exit_confirmed"):
                decisions[key]["worker_exit_ms"] = round(d["worker_exit_s"]*1000, 4)
        if event == "SCORE_FINISHED":
            decisions[key]["age_entry_ms"] = round(d["age_at_entry_s"]*1000, 4)
        if event in ("FINDING", "DECISION_TIMEOUT", "UNUSABLE") and key in decisions:
            rec = decisions[key]
            if rec["elapsed_ms"] is None:
                rec["elapsed_ms"] = round(1000*(now-rec["started"]), 4)
            rec["status"] = d["reason"] if event == "UNUSABLE" else event
            if event == "FINDING" and d.get("reason") == "WINDOW_WARMUP":
                rec["status"] = "WINDOW_WARMUP"
        if event == "ORDER_SENT":
            key = d["order"]["decision_id"]
            age = d["age_at_dispatch_s"]
            require(0 <= age <= 1, "stale dispatch")
            if key in decisions:
                decisions[key]["age_dispatch_ms"] = round(age*1000, 4)
        if event == "HALT_REQUESTED":
            order = d["order"]
            starts[order["stop_request_id"]] = order["accepted_at"]
        if event == "REST_CONFIRMED":
            stop_times.append((now-starts[d["evidence"]["stop_request_id"]])*1000)
    for r in decisions.values():
        del r["started"]
        require(r["elapsed_ms"] is not None and r["status"] != "INCOMPLETE", "unfinished decision")
    return list(decisions.values()), stop_times


def _controlled(delay, phase, features):
    if delay:
        time.sleep(delay)
    return abs(features[0])


def trial(case, index, db, polling=False, isolate=False, prewarm=False, history=None):
    clock = time.perf_counter
    delay = {"stale_result": 1.10, "three_timeouts": 2.055}.get(case, 0.)

    adapter = FakeAdapter(clock, "A")
    detector = (history.configure(adapter, delay) if history else
                replace(fixture_detector(), score=partial(_controlled, delay)))
    with Engine(adapter, detector=detector, db=db, clock=clock, isolate=isolate) as engine:
        rt = engine._rt
        if prewarm:
            engine._executor.prewarm(detector)

        def tick():
            engine.heartbeat(HOUSEHOLD)
            engine.tick()
            if polling:
                time.sleep(.002)
            else:
                engine.wait_for_work(.002)

        def until(condition, deadline=15.):
            limit = clock() + deadline
            while not condition():
                require(clock() < limit and not rt.broken and not rt.lost,
                        ("probe failed", case, rt.view()))
                tick()

        until(lambda: "START" in rt.allowed())
        engine.submit(intent({}, "START", profile_version="shirt-1", prepared=True), HOUSEHOLD)
        until(lambda: rt.t.live)
        task = rt.t.task_id
        if case == "stale_entry":
            # Occupy the sole worker; this queued image becomes stale before inference.
            executor = engine._executor._supervisor if isolate else engine._executor
            executor.submit(time.sleep, 1.10)
        if case == "stale_dispatch":
            # Late delivery of a newly captured frame, then a pre-send scheduler delay.
            until(lambda: rt.t.clear.count == 2 and rt.acquisition is not None)
            adapter.auto_observation = False
            release = clock() + .56
            until(lambda: clock() >= release)
            adapter.age_s = .51
            adapter.auto_observation = True
            until(lambda: rt.accepted is not None)
            time.sleep(.54)
            tick()
            require(rt.t.unusable == 1, "missed injected dispatch expiry")
        if case == "normal":
            until(lambda: rt.t.state == "COMPLETED")
            require(len(adapter.executed) == 3, "normal run not complete")
        elif case == "three_timeouts":
            until(lambda: rt.t.state == "WAITING_ASSISTANCE" and rt.stop == "CONFIRMED")
            require(rt.t.reason == "THREE_UNUSABLE", "timeout escalation missing")
        else:
            until(lambda: rt.t.unusable == 1)
        if case != "normal":
            require(not adapter.executed, "unexpected order after an injected delay")
            receipt = engine.submit(intent(rt.view(), "TERMINATE"), HOUSEHOLD)
            require(receipt["disposition"] == "QUEUED", receipt)
            until(lambda: rt.t.state == "TERMINATED" and rt.stop == "CONFIRMED")
        record = engine.record(HOUSEHOLD, task)
        return measure(record["events"], case, index, isolate)


def run(out, regular=20, cpu=None, polling=False, isolate=False, prewarm=False, history=None):
    require(not prewarm or isolate, "prewarm needs an isolated scorer")
    out.mkdir(parents=True, exist_ok=False)
    observations, stops = [], []
    cases = ["normal"]*regular + ["stale_entry", "stale_result", "stale_dispatch", "three_timeouts"]
    for index, case in enumerate(cases, 1):
        rows, durations = trial(case, index, out / "private.sqlite3", polling, isolate, prewarm, history)
        observations.extend(rows)
        stops.extend(durations)
    counts = Counter(r["status"] for r in observations)
    expected = {"FINDING": 6*regular+2, "STALE_AT_INFERENCE": 1, "STALE_RESULT": 1,
                "STALE_AT_DISPATCH": 1, "DECISION_TIMEOUT": 3}
    if history:
        expected["WINDOW_WARMUP"] = (2*regular+1) * (history.detector.window-1)
    require(dict(counts) == expected, ("missing or duplicated decisions", counts))
    for row in observations:
        if row["age_entry_ms"] is not None and row["status"] != "STALE_AT_INFERENCE":
            require(row["age_entry_ms"] <= 1000, "scoring used a stale input")
        if row["status"] == "STALE_RESULT":
            require(1000 < row["elapsed_ms"] < 2000, "late-result test missed target")
    durations = [r["elapsed_ms"] for r in observations]
    completed = [r["elapsed_ms"] for r in observations if r["status"] != "WINDOW_WARMUP"]
    timeouts = [r["worker_deadline_ms"] for r in observations if r["status"] == "DECISION_TIMEOUT"]
    report = dict(schema="a3-t18/1", source="synthetic", evaluation_eligible=False,
                  scope="asynchronous hold policy, event start to finding or cancellation, no UI or SDK",
                  cpu=cpu or platform.processor(), os=platform.system(), python=platform.python_version(),
                  sqlite=sqlite3.sqlite_version, sqlite_sync="FULL", clock="time.perf_counter",
                  resolution_s=time.get_clock_info("perf_counter").resolution,
                  model="fixture-distance/1 + controlled delays", camera="none, scalar fixture",
                  history=1, gpu=None, network=None, concurrency="one control loop and one scorer",
                  scheduler="polling" if polling else "event_or_deadline", poll_interval_s=.002,
                  regular_tasks=regular, injected_tasks=4, decisions=len(observations),
                  statuses=dict(counts), unusable=len(completed)-counts["FINDING"],
                  deadline_target_ms=2000, timeout_observed_ms=timeouts,
                  timeout_origin="worker submission after durable decision-start event",
                  worst_timeout_overshoot_ms=round(max(0., max(timeouts)-2000), 4),
                  quantiles="nearest rank, all decisions including failures",
                  decision_timing=stats(durations),
                  scored_dispatch_count=sum(r["age_dispatch_ms"] is not None for r in observations),
                  max_scored_dispatch_age_ms=max(r["age_dispatch_ms"] or 0. for r in observations),
                  fixture_halt_only=dict(n=len(stops), max_ms=round(max(stops), 4), **stats(stops)),
                  injected_case_motion_count=0)
    if history:
        report.update(model=history.detector.method, historical_inputs=history.source,
                      camera="offline ResNet18 features from archived A, synthetic capture times",
                      history=history.detector.window, non_warmup=len(completed),
                      non_warmup_timing=stats(completed),
                      exclusions="window initialization reported separately, all failures retained")
    if isolate:
        exits = [r["worker_exit_ms"] for r in observations if r["status"] == "DECISION_TIMEOUT"]
        report.update(concurrency="one writer, one supervisor and one disposable scoring process",
                      isolation="spawn", stop_after_ms=STOP_AFTER_S*1000,
                      worker_exit_ms=exits,
                      worker_exit_confirmed_by_deadline=sum(v is not None and v <= 2000 for v in exits),
                      timeouts_seen_by_deadline=sum(v <= 2000 for v in timeouts),
                      entry_age="conservative bound using local IPC round trip",
                      startup_included=not prewarm, overlap_launch_with_boot=prewarm)
    with (out / "t18-decisions.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, observations[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(observations)
    with (out / "t18.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, allow_nan=False, indent=2)
        f.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cpu", help="Optional CPU model only")
    parser.add_argument("--polling", action="store_true", help="Reference wait strategy")
    parser.add_argument("--isolate", action="store_true", help="Disposable service score process")
    parser.add_argument("--prewarm", action="store_true", help="Start scorer during boot checks")
    args = parser.parse_args()
    print(json.dumps(run(args.out, cpu=args.cpu, polling=args.polling, isolate=args.isolate,
                         prewarm=args.prewarm), indent=2))
