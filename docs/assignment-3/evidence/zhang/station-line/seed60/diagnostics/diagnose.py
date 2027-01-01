"""Recompute seed60 failure signatures from two read-only runs directories."""
import argparse
import csv
import json
from itertools import groupby
from pathlib import Path

import numpy as np


def read(file):
    return json.loads(file.read_bytes())


def vector(x):
    return np.asarray(x, dtype=float)*1000


def axes(out, name, v):
    for k, x in zip("xyz", v):
        out[name+"_"+k] = x


def diagnose(f, number, ring, task=None):
    q = read(f/"quality-input.json")
    device = read(f/"device.json")
    if task is not None and device["task"] != task:
        raise ValueError(("task", number))
    trace = device["trace"]
    obs = [x for x in trace if "observation" in x]
    legs = [list(g) for _, g in groupby(obs, lambda x: x["leg"])]
    release = next(g[-1] for g in legs if g[0]["leg"] == "release")
    opened = next(x for x in trace if x.get("pad", {}).get("command") == "open")
    if abs(release["sim_s"]-opened["sim_s"]) > 1e-5:
        raise ValueError("missing release observation")
    right = next(x for x in obs if x["leg"] == "approach" and x["sim_s"] > opened["sim_s"])
    hem = next(x for x in obs if x["leg"] == "hem")
    goal = vector(q["targets_m"][6])
    samples = vector([s["positions_m"] for s in q["samples"]])
    norms = np.linalg.norm(samples[:, 6]-goal, axis=1)
    limit = 40*(q["shoulder_m"]+q["hem_m"])
    if samples.shape != (25, 8, 3) or not np.isfinite(samples).all():
        raise ValueError("bad samples")
    out = dict(item=number, limit=limit, min_err=norms.min(), max_err=norms.max(),
               over=int((norms > limit).sum()))
    lower = next(x for x in trace if "left_lower_m" in x)
    axes(out, "command", vector(lower["left_lower_m"]))
    axes(out, "pad", vector(opened["pad"]["centre_m"]))
    clear = next(x for x in obs if x["leg"] == "clear")
    axes(out, "dock", vector(q["initial_m"][6]))
    axes(out, "start", vector(obs[0]["landmarks_m"][6]))
    at_open = vector(np.load(f/(release["observation"]+".npy"), allow_pickle=False))
    local = at_open[ring]-vector(release["landmarks_m"][6])
    axes(out, "ring", local.mean(axis=0))
    out["ring_span"] = np.linalg.norm(local, axis=1).mean()
    for key, r in (("open", release), ("clear", clear), ("right", right), ("hem", hem)):
        out[key+"_tick"] = round((r["sim_s"]-release["sim_s"])*60)
        axes(out, key, vector(r["landmarks_m"][6])-goal)
    end = samples.mean(axis=0)
    axes(out, "mean", end[6]-goal)
    # Sensitivity to one coordinate, not a counterfactual physics rollout.
    for k, axis in enumerate("xyz"):
        out["without_"+axis] = np.linalg.norm(
            np.delete(samples[:, 6]-goal, k, axis=1), axis=1).max()
    delta = end-vector(right["landmarks_m"])
    axes(out, "cuff_delta", delta[6])
    axes(out, "torso_delta", delta[[0, 1, 4]].mean(axis=0))
    axes(out, "relative", delta[6]-delta[[0, 1, 4]].mean(axis=0))
    if (f/"outfeed.json").exists():
        rows = read(f/"outfeed.json")["rows"]
        a = vector([r["landmarks_m"] for r in rows])
        b = vector([r["carrier_m"] for r in rows])
        d = a[:, :, :2]-a[0, :, :2]-(b-b[0])[:, None, :2]
        drift = np.linalg.norm(d, axis=2)
        t, j = np.unravel_index(drift.argmax(), drift.shape)
        out.update(peak=drift.max(), tick=t, landmark=j+1, final=drift[-1].max(),
                   above=int((drift.max(axis=1) > 35).sum()), hem_height=a[0, 3, 2],
                   hem_peak=drift[:, 3].max(), collar_peak=drift[:, 4].max(),
                   spread=np.linalg.norm(d[:, 3]-d[:, 4], axis=1).max())
        if number == 52:
            outside = np.flatnonzero(drift.max(axis=1) > 35)
            print("exceedance", rows[outside[0]]["step"], rows[outside[-1]]["step"])
            for i in [0, 48, 108, 168, 210, 226, 240, 274, 342]:
                print("52 tick", i, rows[i]["step"], np.round(d[i], 3).tolist())
    if (f/"handoff.json").exists():
        u = read(f/"handoff.json")["rows"][-1]
        v = read(f/"infeed.json")["rows"][0]
        diff = vector(v["landmarks_m"])-vector(u["landmarks_m"])
        out.update(gap=v["step"]-u["step"], continuity=abs(diff).max(),
                   x04=diff[3, 0], tray_change=abs(vector(v["carrier_m"])-vector(u["carrier_m"])).max())
        if number == 53:
            print("53", u["step"], v["step"], np.round(diff, 3).tolist())
    if not all(np.isfinite(x) for x in out.values() if not isinstance(x, str)):
        raise ValueError(("non-finite diagnostic", number))
    return {k: round(float(v), 5) if isinstance(v, (float, np.floating)) else v
            for k, v in out.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("first", type=Path)
    p.add_argument("extra", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--short", type=Path, help="optional original six-piece run folder")
    args = p.parse_args()
    with Path("docs/assignment-3/evidence/zhang/station-line/seed60/items.csv").open(
            encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    data = []
    for i, row in enumerate(rows, 1):
        path = (args.first if i <= 30 else args.extra)/row["相对录像路径"].split("/media/")[0]
        if i == 1:
            # Select once on #1 at dock, then track identical material indices.
            flat = vector(np.load(path/"flat.npy", allow_pickle=False))
            centre = vector(read(path/"quality-input.json")["initial_m"][6])
            offsets = np.linalg.norm(flat-centre, axis=1)
            ring = (offsets >= 40) & (offsets < 100)
            print("ring points", int(ring.sum()))
        rec = diagnose(path, i, ring, row["任务号"])
        if abs(rec["max_err"]-float(row["左袖最大_mm"])) > .001:
            raise ValueError(("sleeve", i))
        if abs(rec["limit"]-float(row["偏差上限_mm"])) > .001 or (
                rec["over"] != int(row["左袖超限样本数"])):
            raise ValueError(("quality", i))
        if abs(rec.get("peak", 0)-float(row["出料最大滑移_mm"] or 0)) > .001:
            raise ValueError(("slip", i))
        data.append(rec)
    if (len(data) != 60 or sum("peak" in x for x in data) != 58
            or sum("gap" in x for x in data) != 52
            or [x["item"] for x in data if x["over"]] != [1, 31]
            or [x["item"] for x in data if x.get("peak", 0) > 35] != [52]
            or [x["item"] for x in data if x.get("continuity", 0) > 3] != [53]):
        raise ValueError("unexpected failure set")
    if args.short:
        f = next(x.parent for x in args.short.glob("*/line/profile.json") if read(x)["piece"] == 1)
        with Path("docs/assignment-3/evidence/zhang/station-line/seed30/repeat-six.csv").open(
                encoding="utf-8-sig") as stream:
            short_id = next(csv.DictReader(stream))["上轮任务号"]
        short = diagnose(f, "short", ring, short_id)
        a = data[0]
        def difference(prefix):
            return np.linalg.norm([a[prefix+k]-short[prefix+k] for k in "xyz"])
        print("short vs 1 distances", {p: round(float(difference(p)), 3)
              for p in ("dock_", "start_", "open_", "ring_", "clear_", "right_", "hem_", "mean_")})
        data_short = [short]
    else:
        data_short = []
    with args.output.open("x", encoding="utf8", newline="") as stream:
        fields = dict.fromkeys(k for x in data for k in x)
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(data+data_short)
    for k in ("ring_x", "ring_y", "ring_z", "ring_span", "open_x", "open_y", "clear_x", "clear_y", "right_x", "right_y", "hem_x", "mean_x", "relative_x",
              "peak", "hem_height", "hem_peak", "spread", "gap", "continuity"):
        values = [x[k] for x in data if k in x and x["over"] == 0
                  and (k not in ("peak", "hem_height", "hem_peak", "spread") or x["item"] != 52)
                  and (k not in ("gap", "continuity") or x["item"] != 53)]
        print(k, np.round(np.percentile(values, [0, 50, 100]), 3))


if __name__ == "__main__":
    main()
