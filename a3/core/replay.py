"""P2: compare methods on archived simulation RGB, never on live actuators.

Run python -m a3.core.replay --help from the checkout. Generates a small
shareable summary and optional private per-frame data, not a product verdict.
"""
import argparse
import json
import math
import platform
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from .detectors import Monitor, Registry, distance_detector, identity, rnd_detector


REVIEW = Path(__file__).resolve().parents[2] / "docs/research/zhangmingbo/shared-pre-artifacts-20261109/archive-manifest.json"


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique_trial(folder):
    found = list(folder.glob("*/manifest.json"))
    require(len(found) == 1, f"expected a single raw trial in {folder}")
    return found[0].parent


def trusted_model(root, encoder):
    from research_tools.detection_encoder import file_hash
    from research_tools.observation_detector import load_package

    reference = read(REVIEW)
    package = root / "detector-b9df07d4"
    artifacts = next(a for a in reference["archives"] if a["file"] == "detector-b9df07d4.zip")
    hashes = {f["path"]: f["sha256"] for f in artifacts["files"]}
    for name in ("manifest.json", "detector.pt"):
        require(file_hash(package / name) == hashes[name], "detector archive mismatch")
    manifest = read(package / "manifest.json")
    require(manifest["package_id"] == reference["package_id"], "not reviewed")
    return load_package(package, encoder_reference=encoder.reference,
                        context_reference=manifest["context_reference"])


def load_trial(folder, fingerprint, context, evaluation):
    """Only files under this folder and pinned to the review are read."""
    import numpy as np
    from research_tools.detection_encoder import file_hash
    from research_tools.prepare_pre_normal_detector import (
        controller_phase_at, detector_context_reference,
    )

    manifest = folder / "manifest.json"
    require(file_hash(manifest) == fingerprint, "unreviewed trial manifest")
    m = read(manifest)
    hashed = {f["file"]: f["sha256"] for f in m["files"]}
    for name in ("observation-trace.json", "pre-demo-events.jsonl", "rgb-frames.npz",
                 "continuation-context.json", "full-fold-recovery.json"):
        require(file_hash(folder / name) == hashed[name], f"unexpected content: {name}")
    record = read(folder / "full-fold-recovery.json")
    ctx = detector_context_reference(read(folder / "continuation-context.json"),
                                     record["garment"], separate_sleeves=True)
    require(ctx == context, "controller context mismatch")
    trace = read(folder / "observation-trace.json")
    trial = trace["trial_id"]
    events = [json.loads(s) for s in (folder / "pre-demo-events.jsonl").read_text(
        encoding="utf-8").splitlines()]
    require(trial == record["trial_id"] == m["trial_id"]
            and all(e["trial_id"] == trial for e in events), "cross-trial inputs")
    observations = trace["observations"]
    if evaluation:
        by_id = {o["observation_id"]: o for o in observations}
        selected = [(by_id[e["observation"]["observation_id"]], e) for e in events
                    if e["kind"] in ("OFFICIAL_DETECTION", "PREFLIGHT_REDETECTION")]
    else:
        require(record["injection"] is None and record["recovery_enabled"] is False,
                "fit/calibration require normal inputs")
        seen = set()
        selected = []
        for obs in observations:
            if obs["rendering_frame"] not in seen:
                selected.append((obs, None))
                seen.add(obs["rendering_frame"])

    with np.load(folder / "rgb-frames.npz", allow_pickle=False) as a:
        rgb = a["rgb"]
    require(rgb.dtype == np.uint8 and rgb.shape[1:] == (480, 640, 3), "bad camera profile")
    rows = []
    last = -1
    for obs, event in selected:
        t = obs["rendering_time_s"]
        i = obs["frame_index"]
        require(t > last and 0 <= i < len(rgb), "frame order or index")
        last = t
        phase = controller_phase_at(events, t, separate_sleeves=True)[0]
        if event:
            require(phase == event["observation"]["phase"]
                    and t == event["observation"]["sim_time_s"], "phase mismatch")
        # Historical generation resets are held fixed for both methods.
        rows.append(dict(frame_id=str(obs["rendering_frame"]), phase=phase, index=i,
                         sim_time_s=t, observation_id=obs["observation_id"],
                         generation=event["report"]["generation"] if event else 0,
                         kind=event["kind"] if event else "NORMAL_REFERENCE",
                         reference=event["report"] if event else None))
    return trial, rows, rgb


def encode_trial(folder, digest, detector, encoder, evaluation):
    trial, rows, rgb = load_trial(folder, digest, detector.context, evaluation)
    supported = dict(detector.thresholds)
    for r in rows:
        if r["phase"] in supported:
            r["features"] = tuple(encoder.encode([rgb[r["index"]]])[0].tolist())
    return trial, rows


def feed(monitor, trial, row):
    d = monitor.detector
    raw = d.score(row["phase"], row["features"]) if "features" in row else None
    return monitor.observe_score(trial, row["generation"], row["phase"],
                                 row["frame_id"], row["sim_time_s"], raw)


def fit_rms(spec, train, calibration):
    """Predeclared RMS to centroid, threshold = maximum normal causal mean."""
    centers = {}
    for phase, _ in spec.thresholds:
        vectors = [r["features"] for r in train if r["phase"] == phase]
        require(vectors, "missing fit phase")
        centers[phase] = [math.fsum(c) / len(vectors) for c in zip(*vectors)]
    options = dict(context=spec.context, encoder=spec.encoder, window=spec.window,
                   max_gap_s=spec.max_gap_s)
    temporary = distance_detector(centers, dict.fromkeys(centers, 0.0), **options)
    maxima = []
    for trial, rows in calibration:
        monitor = Monitor(temporary)
        per_phase = {}
        for row in rows:
            f = feed(monitor, trial, row)
            if f.score is not None:
                k = row["phase"]
                per_phase[k] = max(per_phase.get(k, 0), f.score)
        require(per_phase.keys() == centers.keys(), "incomplete calibration trial")
        maxima.append(per_phase)
    thresholds = {p: max(m[p] for m in maxima) for p in centers}
    return distance_detector(centers, thresholds, **options), maxima, centers


def stats(values):
    ordered = sorted(values)
    return {f"p{p}_ms": round(ordered[math.ceil(p * len(values) / 100) - 1], 5)
            for p in (50, 95)}


def compare(trial, rows, detectors, output):
    registry = Registry(*detectors)
    summary, responses = {}, {}
    for index, d in enumerate(detectors):
        monitor = Monitor(registry.select(d.method, calibration=d.calibration, context=d.context,
                                          encoder=d.encoder, source="replay"))
        timings, alarms, statuses, differences = [], [], Counter(), []
        scored = []
        for row in rows:
            start = time.perf_counter_ns()
            finding = feed(monitor, trial, row)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            if "features" in row:
                timings.append(elapsed)
            if index == 0:
                ref = row["reference"]
                for field in ("status", "reason"):
                    require(getattr(finding, field) == ref[field], "RND categorical mismatch")
                for field in ("raw_score", "score", "threshold"):
                    actual = getattr(finding, field)
                    require((actual is None) == (ref[field] is None), "RND null mismatch")
                    if actual is not None:
                        differences.append(abs(actual - ref[field]))
                        require(differences[-1] <= 1e-5, "RND score mismatch")
            if row["kind"] == "OFFICIAL_DETECTION":
                statuses[finding.status if finding.status != "UNKNOWN" else finding.reason] += 1
                if finding.status == "ANOMALY":
                    alarms.append(round(row["sim_time_s"], 6))
            else:
                statuses["refresh_" + finding.status] += 1
            observation = {k: v for k, v in row.items() if k not in ("features", "reference")}
            result = dict(trial_id=trial, method=d.method, **observation, **asdict(finding))
            scored.append(result)
            if output:
                output.write(json.dumps(result, allow_nan=False) + "\n")
        responses[d.method] = scored
        summary[d.method] = dict(counts=dict(statuses), main_alarm_sim_s=alarms,
                                 observations=len(scored), supported=len(timings),
                                 scoring_only=stats(timings), predictions_sha256=identity(scored),
                                 max_absolute_reference_delta=max(differences) if differences else None)
    conflicts = []
    for left, right in zip(*responses.values()):
        require(left["observation_id"] == right["observation_id"], "unpaired replay")
        if left["status"] != right["status"]:
            conflicts.append(dict(observation_id=left["observation_id"], frame=left["frame_id"],
                                  sim_time_s=left["sim_time_s"], phase=left["phase"],
                                  methods={v["method"]: {k: v[k] for k in ("status", "score", "threshold")}
                                           for v in (left, right)}))
    return dict(by_method=summary, disagreements=conflicts)


def run(original, assets, weights, output, artifact_dir=None):
    import torch
    import numpy
    import PIL
    from research_tools.detection_encoder import FrozenRGBEncoder

    torch.set_num_threads(1)
    encoder = FrozenRGBEncoder(weights)
    model, meta = trusted_model(assets, encoder)
    rnd = rnd_detector(model, meta)
    sources = []
    seen = set()

    def get(root, sha, use):
        trial, rows = encode_trial(unique_trial(root), sha, rnd, encoder, use == "development_replay")
        require(trial not in seen, "split overlap")
        seen.add(trial)
        sources.append(dict(trial_id=trial, use=use, sha256=sha, frames=len(rows)))
        return trial, rows

    normal_dirs = [original / ("normal-%02d" % i) for i in (1, 2, 3)]
    normal_dirs.extend(assets / "normal-calibration-v2" / name for name in ("normal-01", "normal-02"))
    references = meta["normal_data"]["fit"] + meta["normal_data"]["calibration"]
    require(len(references) == 5 and len(meta["normal_data"]["fit"]) == 1, "split mismatch")
    normal = [get(root, ref["source_reference"].split("=")[-1], "fit" if i == 0 else "calibration")
              for i, (root, ref) in enumerate(zip(normal_dirs, references))]
    rms, maxima, centers = fit_rms(rnd, normal[0][1], normal[1:])
    if artifact_dir:
        with (artifact_dir / "centroids.json").open("x", encoding="utf-8") as f:
            json.dump(dict(spec=rms.metadata(), centers=centers), f, allow_nan=False)
    results = {}
    for pack in read(REVIEW)["archives"]:
        if not pack["file"].startswith("official-"):
            continue
        hashes = [f["sha256"] for f in pack["files"] if f["path"].endswith("/manifest.json")
                  and f["path"].count("/") == 1]
        require(len(hashes) == 1, "ambiguous archive")
        trial, rows = get(assets / Path(pack["file"]).stem, hashes[0], "development_replay")
        results[trial] = compare(trial, rows, [rnd, rms], output)
    require(len(results) == 2, "missing development trials")
    return dict(schema="a3-p2-replay/1", scope="fixed recorded histories, not independent trials or T18",
                device="cpu", threads=1, python=platform.python_version(), torch=torch.__version__,
                numpy=numpy.__version__, pillow=PIL.__version__, sources=sources,
                methods=[rnd.metadata(), rms.metadata()], calibration_maxima=maxima, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "assets", "weights", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    with (args.out / "predictions.jsonl").open("x", encoding="utf-8") as output:
        result = run(args.original, args.assets, args.weights, output, args.out)
    (args.out / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n",
                                            encoding="utf-8")
    print(json.dumps(result["results"], indent=2))
