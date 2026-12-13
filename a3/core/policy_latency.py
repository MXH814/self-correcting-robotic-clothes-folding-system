"""T18 with a frozen 512-dimensional method and historical inputs on synthetic clocks.

Only the features are archived. The wall clock, scheduler and SQLite are real.
Synthetic motion and repeated inputs qualify this as a timing probe only.
"""
import argparse
import json
import time
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from .assembly import PINNED, load_centroids
from .detectors import Detector, identity
from .replay import encode_trial, read, require, unique_trial


def _slow_score(function, delay, phase, features):
    time.sleep(delay)
    return function(phase, features)


@dataclass
class History:
    detector: Detector
    vectors: dict
    source: dict

    def configure(self, adapter, delay):
        # Repeat the same archived seven left and seven right feature vectors
        # across runs. Do not copy timestamps, geometry or labels into the fixture.
        detector = self.detector
        streams = {phase: iter(values) for phase, values in self.vectors.items()}

        def supply(obs, purpose):
            if purpose == "MONITOR" and obs["expected_hold"]:
                obs.update(embedding=next(streams[obs["phase"]]), encoder_reference=detector.encoder,
                           context_reference=detector.context)

        adapter.mutate_observation = supply
        return replace(detector, score=partial(_slow_score, detector.score, delay)) if delay else detector


def prepare(assets, weights, centroids):
    import torch
    from research_tools.detection_encoder import FrozenRGBEncoder

    torch.set_num_threads(1)
    encoder = FrozenRGBEncoder(weights)
    detector = load_centroids(centroids)
    require(detector.encoder == encoder.reference, "encoder identity")
    item = next(r for r in read(PINNED)["sources"]
                if r["trial_id"].startswith("db18b274-") and r["use"] == "development_replay")
    folder = unique_trial(assets / ("official-A-" + item["trial_id"][:8]))
    trial, rows = encode_trial(folder, item["sha256"], detector, encoder, True)
    require(trial == item["trial_id"], "A replay identity")
    vectors, frames = {}, {}
    for phase, _ in detector.thresholds:
        chunk = [r for r in rows if r["phase"] == phase][:detector.window + 2]
        require(len(chunk) == detector.window + 2 and len({r["generation"] for r in chunk}) == 1,
                "incomplete phase")
        require(all(0 < b["sim_time_s"]-a["sim_time_s"] <= detector.max_gap_s
                    for a, b in zip(chunk, chunk[1:])), "interrupted phase")
        frames[phase] = [r["frame_id"] for r in chunk]
        vectors[phase] = [r["features"] for r in chunk]
    source = dict(trial_id=trial, frames=frames, feature_sha256=identity(vectors),
                  unique_frames=sum(len(v) for v in frames.values()),
                  encoder=encoder.reference, calibration=detector.calibration,
                  scope="repeated archived vectors, no online encoding or device transport")
    return History(detector, vectors, source)


if __name__ == "__main__":
    from .latency import run
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("assets", "weights", "centroids", "out"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--cpu")
    args = parser.parse_args()
    history = prepare(args.assets, args.weights, args.centroids)
    print(json.dumps(run(args.out, cpu=args.cpu, isolate=True, prewarm=True,
                         history=history), indent=2))
