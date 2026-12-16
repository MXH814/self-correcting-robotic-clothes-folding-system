"""Reproduce the 2026-12-16 AI diagnostic supplement from immutable release ZIPs."""
import argparse
import csv
import hashlib
import io
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent

FILES = {
    "01-hu-p3-blind-52.zip": "8939af6eaf779ec7553ffeaa51968bbfdbfab779b507db4707b2219a1d4831c9",
    "02-hu-p4-endpoints.zip": "093a6469c8f67c4d4cfd558aa1cfcda5ffee815ec0e4b79d583fb93c2c8115f0",
    "04-ma-p4-raw.zip": "7a5a30325fc4b0e8521f755bd8d74f72edfc384fc0cbd2c07dbb515b5c3d8304",
    "06-hu-pad-endpoints.zip": "57ccb28677c7a89671852b51c2aa227a6e31ad7233f4a1afe6d7a61511ae4c82",
    "07-ma-pad-raw.zip": "5be3cf2a64db26a0c5ffa5380900ea5a0ed8350a1491b24f8bcd6d0d5bfc6d6f",
}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(folder, prefix):
    name = next(k for k in FILES if k.startswith(prefix + "-"))
    path = folder / name
    require(sha(path.read_bytes()) == FILES[name], name)
    z = ZipFile(path)
    for line in z.read("SHA256SUMS.txt").decode("utf-8-sig").splitlines():
        digest, member = line.split("  ", 1)
        require(sha(z.read(member)) == digest, member)
    return z


def table(z, name):
    return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))


def check_window_key(windows, key):
    """Require the original trial, phase and ordered observation IDs for every code."""
    require(isinstance(key, dict) and len(key) == len(windows), "key window count")
    for i, (trial, window) in enumerate(windows, 1):
        code = f"W{i:03}"
        expected = dict(trial_id=trial["trial_id"], phase=window["phase"], ids=window["ids"])
        require(key.get(code) == expected, "window key mismatch: " + code)


def compare_windows(z, out, key_path=None):
    data = (HERE / "review.csv").read_bytes().replace(b"\r\n", b"\n")
    require(sha(data) == "a6db23de8d7092810b3d0b0a4488b4e6d6dfa9a1e9a17cb239b981bc014c37ee",
            "visual pass changed")
    labels = list(csv.reader(io.StringIO(data.decode())))[1:]
    obs = defaultdict(list)
    for row in table(z, "observations.csv"):
        obs[row["window"]].append(row)
    # A reconstruction alone cannot authenticate the order within a trial.
    trials = json.loads((HERE.parent.parent / "zhang/combined-trials.json").read_bytes())
    windows = [(t, w) for t in sorted(trials, key=lambda r: (r["block_id"], r["method"]))
               for w in t["windows"] if w["phase"] != "closed" and w["valid_rgb"] == len(w["ids"])]
    random.Random(23).shuffle(windows)
    require(len(labels) == len(windows) == len(obs) == 52, "window count")
    if key_path is None:
        print("P3 PROVISIONAL: original key.json not supplied")
    else:
        data = key_path.read_bytes()
        check_window_key(windows, json.loads(data))
        print("P3 mapping matches supplied key, SHA-256", sha(data))
    pairs = set()
    with (out / "p3-comparison.csv").open("x", newline="", encoding="utf8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("window trial_alias frames sim_s primary secondary min_abs_sum_rad "
                        "max_abs_sum_rad provisional_phase geometry observable missing".split())
        for i, ((code, label, *_), (trial, window)) in enumerate(zip(labels, windows), 1):
            frames = obs[code]
            legal = window["phase"] == "legal_release"
            require(code == f"W{i:03}" and len(frames) == len(window["ids"]) == 8, code)
            angles = []
            for j, frame in enumerate(frames, 1):
                pairs.add((frame["trial_alias"], trial["trial_id"]))
                require(frame["frame"] == str(j) and frame["observation_alias"] == f"{code}-{j}"
                        and frame["rgb_valid"] == "True" and frame["stage"] == "LEFT"
                        and frame["legal_release"] == str(legal)
                        and frame["expected_hold"] == str(not legal)
                        and abs(float(frame["relative_sim_s"]) - (j-1)*.05) < 1e-6, code)
                angles.append(sum(abs(float(frame[f"finger_{k:02}_rad"])) for k in range(24)))
            secondary = "计划释放" if legal else {"未持有": "张指", "持有": "闭指外观",
                                                "不确定": "衣层遮挡"}[label]
            writer.writerow([code, frames[0]["trial_alias"], "1-8", "0-0.35", label, secondary,
                             round(min(angles), 4), round(max(angles), 4), window["phase"],
                             window["reference"], window["observable"], window["missing"]])
    require(len(pairs) == len({a for a, _ in pairs}) == len({b for _, b in pairs}) == 15,
            "alias mismatch")


def passive(samples, rest):
    require(len(samples) == 9 and samples[-1]["sim_s"] == rest, "rest clock")
    for a, b in zip(samples, samples[1:]):
        dt = b["sim_s"] - a["sim_s"]
        require(0 < dt <= .020 and b["step"] == a["step"] + 1, "sample gap")
        for side in ("left", "right"):
            speed = b[side]["q_rad_s"]
            require(len(speed) == 30 and all(abs(x) <= .01 for x in speed), "joint speed")
            u, v = a[side]["tips_m"], b[side]["tips_m"]
            require(len(u) == len(v) == 5 and all(
                abs(math.dist(u[0], u[k]) - math.dist(v[0], v[k])) <= .005 * dt
                for k in range(1, 5)), "tip opening")


def rescore(raw, base, data):
    import numpy as np
    from review import quality

    def mesh(name):
        return np.load(io.BytesIO(raw.read(base + name + ".npy")), allow_pickle=False)

    ids = np.asarray(data["patches"])
    require(ids.shape == (8, 6) and len(np.unique(ids)) == 48 and
            ids.min() >= 0 and ids.max() < 9844, "patches")
    flat, end = mesh("settled"), mesh("endpoint")
    require(flat.shape == (9844, 3) and end.shape == (25, 9844, 3)
            and np.isfinite(end).all() and np.abs(end).max() <= 5, "mesh")
    initial = flat[ids].mean(axis=1)
    np.testing.assert_allclose(initial, data["initial_m"], atol=1e-10, rtol=0)
    target = initial.copy()
    target[[2, 3, 5], 1] = initial[:2, 1].mean()
    target[[2, 3, 5], 2] = .04
    target[6:] = [[.160156, 1.0065818, .035], [-.160156, 1.0065818, .035]]
    np.testing.assert_allclose(target, data["targets_m"], atol=1e-10, rtol=0)
    widths = [math.dist(*initial[k:k+2]) for k in (0, 2)]
    np.testing.assert_allclose(widths, [data["shoulder_m"], data["hem_m"]], atol=1e-10, rtol=0)
    observed = end[:, ids].mean(axis=2)
    np.testing.assert_allclose(observed, [s["positions_m"] for s in data["samples"]],
                               atol=1e-10, rtol=0)
    result = quality(data)
    require(result["quality"] in ("PASS", "FAIL"), "incomplete window")
    w0 = sum(widths) / 2
    errors = np.linalg.norm(observed - target, axis=-1) / w0
    moves = np.linalg.norm(observed[:, None] - observed[None, :], axis=-1) / w0
    metrics = [errors.mean(axis=1).max(), errors.max(), errors[:, 6:].max(),
               np.diagonal(moves, offset=1, axis1=0, axis2=1).max(), moves.max()]
    np.testing.assert_allclose(metrics, list(result["worst"].values()), atol=1e-10, rtol=0)
    return result


def endpoints(view, raw, batch, out):
    rows = table(view, "review.csv")
    runs = {r["trial_id"]: r for r in json.loads(raw.read("p4-runs.json"))}
    require(len(rows) == len(runs) == len({r["trial_id"] for r in rows}) == 12, batch)
    reviews = []
    for row in rows:
        tid = row["trial_id"]
        base = batch + "/" + tid + "/"
        trial = json.loads(raw.read(base + "trial.json"))
        require(sha(raw.read(base + "trial.json")) == row["run_sha256"]
                and all(row[k] == runs[tid][k] for k in ("block_id", "operator", "run_sha256"))
                and all(runs[tid][k] == v for k, v in trial.items() if k not in ("events", "files")),
                tid)
        names = ["passive.json", "quality-input.json", "reference.json"]
        names += [f"end_{i:02}.png" for i in range(25)]
        for name in names:
            digest = sha(view.read(tid + "/" + name))
            require(digest == sha(raw.read(base + name)) == trial["files"][name], name)
        data = json.loads(raw.read(base + "quality-input.json"))
        ref = json.loads(raw.read(base + "reference.json"))
        stages = {"release_0": "left", "release_1": "right", "release_hem": "hem"}
        actual = [stages[e["action"]] for e in trial["events"]
                  if "end" in e and e.get("action") in stages]
        require(all(data[k] == v for k, v in ref.items()) and
                data["required_stages"] == ["left", "right", "hem"] and
                data["completed_stages"] == actual == runs[tid]["completed_stages"] and
                data["physical_anomaly"] == trial["physical_anomaly"], tid)
        passive(json.loads(raw.read(base + "passive.json")), data["rest_sim_s"])
        result = rescore(raw, base, data)
        reviews.append(dict(trial_id=tid, block_id=row["block_id"], run_sha256=row["run_sha256"],
                            evidence_sha256=trial["files"]["quality-input.json"],
                            reviewer="Codex-AI-diagnostic", independent_human_review=False,
                            quality=result["quality"], reasons=result["reasons"],
                            worst_w0={k: round(v, 8) for k, v in result["worst"].items()}))
    with (out / (batch + "-ai-reviews.json")).open("x", encoding="utf8", newline="\n") as f:
        json.dump(reviews, f, indent=2, allow_nan=False)
        f.write("\n")
    print(batch, sum(r["quality"] == "PASS" for r in reviews), "/", len(rows))


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--key", type=Path, help="Original P3 key.json from the producer, after freeze")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with checked(args.archives, "01") as blind:
        compare_windows(blind, args.output, args.key)
    for first, second, name in (("02", "04", "p4-full03"), ("06", "07", "p4-pad02")):
        with checked(args.archives, first) as view, checked(args.archives, second) as raw:
            endpoints(view, raw, name, args.output)
