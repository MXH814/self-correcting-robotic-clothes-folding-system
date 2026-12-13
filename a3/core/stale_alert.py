"""Derive the P1 stale-alert challenge directly from historical B clock deltas."""
import argparse
import json
from pathlib import Path

from .demo import Lab, require
from .fixtures import intent

HISTORY = (Path(__file__).resolve().parents[2] / "docs/research/zhangmingbo"
           / "pre-abc-evidence-20261109/B/pre-demo-events.jsonl")


def reference():
    rows = [json.loads(line) for line in HISTORY.read_text(encoding="utf-8").splitlines()]
    initial = next(r for r in rows if r["kind"] == "OFFICIAL_DETECTION"
                   and r["report"]["status"] == "ANOMALY")
    repeat = next(r for r in rows if r["kind"] == "PREFLIGHT_REDETECTION"
                  and r["sequence"] > initial["sequence"])
    wall = (repeat["clock"]["wall_monotonic_ns"]-initial["clock"]["wall_monotonic_ns"])/1e9
    sim = repeat["observation"]["sim_time_s"]-initial["observation"]["sim_time_s"]
    require(initial["trial_id"] == repeat["trial_id"] and wall > 1. and 0 < sim < 1.,
            "unreviewed source clocks")
    return dict(trial=initial["trial_id"], sequence=[initial["sequence"], repeat["sequence"]],
                frames=[initial["observation"]["frame_id"], repeat["observation"]["frame_id"]],
                wall_delta_s=wall, sim_delta_s=sim)


def exercise(mode, history):
    with Lab("B") as x:
        x.start()
        x.wait("RECOVERING")
        initial = next(e for e in x.record()["events"] if e["event"] == "OBSERVATION")
        x.a.auto_observation = False
        duration = history["wall_delta_s"]
        n = int(duration/.05)
        x.step(n)
        x.a.auto_observation = True
        x.a._sim += history["sim_delta_s"] - .1
        if mode == "cleared":
            x.a.mutate_observation = lambda o, p: o.update(embedding=[.01], deviation_clear=True)
        elif mode == "stale":
            x.a.age_s = duration
        elif mode == "revoked":
            x.submit(intent(x.view(), "PAUSE"))
        else:
            require(mode == "persistent", "unknown challenge")
        x.step(dt=duration-n*.05)
        if mode == "persistent":
            x.until(lambda v: len(x.a.executed) == 1)
            order = x.a.executed[0]
            require(order["recovery_request_id"] == initial["details"]["decision_id"],
                    "request was silently replaced")
            require(order["observation_id"] != initial["details"]["observation_id"]
                    and order["control_generation"] > initial["control_generation"]
                    and x.clock() - order["capture_wall_monotonic_s"] <= 1., "old authorization")
        elif mode == "revoked":
            x.wait("PAUSED", "CONFIRMED")
        else:
            x.wait("WAITING_ASSISTANCE", "CONFIRMED")
        v = x.view()
        require(len(x.a.executed) == v["attempts"] == int(mode == "persistent"),
                "unexpected dispatch or debit")
        fields = ("event", "sequence_no", "control_generation", "state", "authority", "stop",
                  "wall_monotonic_s", "reason_code")
        events = []
        for e in x.record()["events"]:
            if e["event"] not in ("OBSERVATION", "FINDING", "HALT_REQUESTED", "REST_CONFIRMED",
                                  "UNUSABLE", "PREFLIGHT_RENEWAL", "ORDER_ACCEPTED", "ORDER_SENT",
                                  "OLD_GENERATION"):
                continue
            row = {k: e[k] for k in fields}
            data = e["details"]
            for key in ("observation_id", "decision_id", "sim_time_s", "age_at_dispatch_s",
                        "status", "reason", "received_id", "recovery_request_id"):
                if key in data:
                    row[key] = data[key]
            if "order" in data:
                row["order"] = data["order"]
            if "evidence" in data:
                row["stop_request_id"] = data["evidence"]["stop_request_id"]
            events.append(row)
        return dict(scenario=mode, task_id=v["task_id"], state=v["state"], reason=v["reason_code"],
                    attempts=v["attempts"], dispatched=len(x.a.executed), events=events)


def run():
    historical = reference()
    return dict(schema="a3-stale-alert/1", historical=historical, source="synthetic",
                evaluation_eligible=False, scope="clock deltas only, no recorded authorization replayed",
                challenges=[exercise(mode, historical) for mode in
                            ("persistent", "cleared", "stale", "revoked")])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = run()
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    for row in result["challenges"]:
        print(row["scenario"], row["state"], row["reason"], row["dispatched"])
