"""P2 regression: feed five real B frames through both methods and the same synthetic Engine."""
import argparse
import json
from pathlib import Path

from .assembly import PINNED, replay_pair
from .demo import Lab
from .guards import Profile
from .replay import load_trial, read, require, unique_trial


def bridge(detector, window, geometry):
    """Only RGB features and a read-time diagnostic cue come from the archive.

    The wrapper's wall times, machine, stage, eligibility and control context are
    synthetic. No historical wall timestamp is amended or reused as a permit.
    """
    with Lab(detector=detector, profile=Profile(allow_geometry=True)) as x:
        x.a._sim = window[0]["sim_time_s"] - .2
        x.start()
        stream = iter(window)

        def supply(o, purpose):
            require(purpose == "MONITOR", "unexpected control during replay")
            row = next(stream)
            x.a._sim = row["sim_time_s"]
            o.update(frame_id=row["frame_id"], observation_id=row["observation_id"],
                     phase=row["phase"], sim_time_s=x.a._sim, read_sim_time_s=x.a._sim,
                     context_reference=detector.context, encoder_reference=detector.encoder,
                     embedding=row["features"])
            o["proposal"]["observation_id"] = o["observation_id"]
            if row is window[-1]:
                # Keep the physics observation ID distinct. It can veto a
                # conflicting alarm but can never certify a same-frame hold.
                o.update(read_sim_time_s=geometry["observed_sim_s"],
                         hold=dict(status=geometry["status"], source="geometry_diagnostic",
                                   observation_id=geometry["observation_id"],
                                   evidence_ref=geometry["frame_id"]))

        x.a.mutate_observation = supply
        x.until(lambda v: x.a.frames == len(window)+1)
        events = x.record()["events"]
        findings = [e["details"] for e in events if e["event"] == "FINDING"]
        require(len(findings) == 5 and all(d["reason"] == "WINDOW_WARMUP" for d in findings[:-1]),
                "not a single causal window")
        require(not x.a.executed and not x.e._rt.accepted, "probe must not authorize a motion")
        last = findings[-1]
        return dict(method=detector.method, score=last["score"], threshold=last["threshold"],
                    status=last["status"], state=x.view()["state"], reason=x.view()["reason_code"],
                    attempted=x.view()["attempts"], dispatched=len(x.a.executed))


def run(assets, weights, centroids):
    spec = read(PINNED)
    cases = [(k, gap) for k, v in spec["results"].items() for gap in v["disagreements"]]
    require(len(cases) == 1, "expected the reviewed development disagreement")
    trial, gap = cases[0]
    folder = unique_trial(assets / ("official-B-" + trial[:8]))
    digest = next(r["sha256"] for r in spec["sources"] if r["trial_id"] == trial)
    encoder, detectors = replay_pair(assets, weights, centroids)
    actual, rows, rgb = load_trial(folder, digest, detectors[0].context, True)
    require(actual == trial, "trial mismatch")
    i = next(i for i, r in enumerate(rows) if r["observation_id"] == gap["observation_id"])
    window = rows[i-4:i+1]
    require(len(window) == 5 and len({(r["generation"], r["phase"]) for r in window}) == 1,
            "interrupted replay window")
    for r in window:
        r["features"] = tuple(encoder.encode([rgb[r["index"]]])[0].tolist())
    events = [json.loads(s) for s in (folder / "pre-demo-events.jsonl").read_text(
        encoding="utf-8").splitlines()]
    event = next(e for e in events if e.get("observation", {}).get("observation_id")
                 == gap["observation_id"] and e["kind"] == "OFFICIAL_DETECTION")
    geometry = event["request"]["geometry_report"]
    require(geometry["trial_id"] == actual and geometry["status"] == "HELD"
            and geometry["observed_sim_s"] == event["observation"]["read_sim_time_s"]
            and geometry["generation"] == window[-1]["generation"], "reference mismatch")
    outcomes = [bridge(d, window, geometry) for d in detectors]
    for row in outcomes:
        expected = gap["methods"][row["method"]]
        require(row["status"] == expected["status"] and abs(row["score"]-expected["score"]) < 1e-5,
                "engine score disagrees with replay")
    require(outcomes[0]["state"] == "RUNNING" and outcomes[1]["state"] == "WAITING_ASSISTANCE"
            and outcomes[1]["reason"] == "CONFLICT_OR_HOLD_UNCONFIRMED", "missing conflict veto")
    return dict(schema="a3-p2-bridge/1", source="synthetic", evidence_mode="geometry_diagnostic",
                scope="five archived RGB frames inside a software fixture, no execution or ground truth",
                trial_id=trial, event_sequence=event["sequence"], observation_id=gap["observation_id"],
                frame_ids=[r["frame_id"] for r in window], sim_time_s=window[-1]["sim_time_s"],
                physics={k: geometry[k] for k in ("frame_id", "observation_id", "observed_sim_s",
                                                  "status", "provenance")}, results=outcomes)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("assets", "weights", "centroids", "out"):
        p.add_argument("--" + arg, type=Path, required=True)
    a = p.parse_args()
    report = run(a.assets, a.weights, a.centroids)
    with a.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, allow_nan=False, indent=2)
        out.write("\n")
    print(json.dumps(report, indent=2))
